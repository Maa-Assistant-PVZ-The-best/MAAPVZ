// ============================================================
// 通用动作：不需要格子，直接插进顺序链
//
//   · 棋盘右侧的竖排按钮组（点波 / 捡豆 / 加速）+ 末端的「更多」。
//   · 点一下 -> 选择执行链条或暂不编排。
//   · 插进链里的是 key = 'ga:<id>' 的段，没有落点、没有格子。
//   · 「更多」弹窗（#morePicker）目前只有「切换形态」，它**带参数**：
//     槽位 1-8 + 点击次数，段形状 { key:'ga:form', ga:'form', slot:N, times:M }。
//
//   ★ 运行时由 agent/jobset/runtime.py 的 _build_chain_nodes 消费，
//     经 dsl.generic_dsl 编译成 BatchSwipe DSL。
// ============================================================


// ============================================================
// 弹窗逻辑
// ============================================================

// 打开弹窗（gaId = 动作 id）
function jobOpenGenPicker(gaId) {
    const ga = jobGenericActionById(gaId);
    if (!ga) return;

    // ★ 使用神器：没有神器可快照就不开弹窗
    let artShow = null;   // {obj, name, bodyCN} —— 弹窗按「具体神器:体型」展示
    if (gaId === 'artifact') {
        const t0 = jobTables[currentTable];
        const isB0 = jobIsBossBoard();
        const aName0 = t0 ? ((isB0 && t0.bossArtifact) ? t0.bossArtifact : t0.artifact) : null;
        const aObj0 = (typeof jobArtifactOf === 'function') ? jobArtifactOf(aName0) : null;
        if (!aName0 || !aObj0) {
            setStatus('⚠️ 当前' + (isB0 ? 'boss ' : '') + '阵容没有配置神器——先在右侧「神器」板块选一个');
            return;
        }
        const bodyKey = ((typeof jobArtifactInsertBody !== 'undefined' && jobArtifactInsertBody)
            || (isB0 && t0.bossArtifactBody) || (t0 && t0.artifactBody) || 'mid');
        const bodyCN = ({ small: '小体型', mid: '中体型', big: '大体型' })[bodyKey] || bodyKey;
        artShow = { obj: aObj0, name: aName0, bodyCN: bodyCN, isSpecial: (aObj0.type === 'special') };
    }

    const modal = document.getElementById('genPicker');
    if (!modal) return;


    const ico = document.getElementById('gpIco');
    const nm = document.getElementById('gpName');
    const desc = document.getElementById('gpDesc');
    if (artShow) {
        // 使用神器：图标 = 神器本体图，标题 = 「神器名：体型」，描述 = 执行内容
        if (ico) jobAppendIconImg(ico, artShow.obj.img,
            { cls: 'ga-ico-img', size: 56, alt: artShow.name, fallbackText: '🏺' });
        if (nm) nm.textContent = artShow.isSpecial
            ? (artShow.name + '：' + artShow.bodyCN) : artShow.name;
        if (desc) desc.textContent = artShow.isSpecial
            ? ('点神器 -> 点' + artShow.bodyCN + '（之后更换神器不影响已插入的动作）')
            : '点神器（之后更换神器不影响已插入的动作）';
    } else {
        if (ico) jobAppendIconImg(ico, ga.img, { cls: 'ga-ico-img', size: 56, alt: ga.name, fallbackText: ga.icon || '⚡' });
        if (nm) nm.textContent = ga.name;
        if (desc) desc.textContent = ga.desc || '';
    }

    modal.dataset.ga = gaId;
    jobRenderGenTarget();
    modal.classList.add('gp-open');

    // 每次打开都把滚动条置顶，避免上次滚动位置残留
    const body = modal.querySelector('.gp-body');
    if (body) body.scrollTop = 0;
}

// 三种插入弹窗只选执行链条。链名和位置可以改变，选项始终绑定稳定 ID。
function jobRenderChainTarget(prefix) {
    const t = jobTables[currentTable], boss = jobIsBossBoard();
    const select = document.getElementById(prefix + 'Block');
    if (!select || !t) return;
    const plan = jobBlockPlan(t, boss ? boardLate : boardEarly, boss);
    select.innerHTML = '';
    const add = (value, text, type, disabled = false) => {
        const option = document.createElement('option');
        option.value = value;
        option.dataset.chainType = type;
        option.textContent = text;
        option.disabled = disabled;
        select.appendChild(option);
    };
    // 模型：GPT-6，思考强度：未知
    const types = plan.blocks.map((b, i, blocks) => jobBlockType(b, i, blocks, boss));
    for (const [i, b] of plan.blocks.entries()) {
        const skip = jobBlockSkipped(b);
        const type = types[i];
        const mode = skip ? '跳过' : jobChainTypeLabel(type);
        add('block:' + b.id, jobPlacementLabel({ ...b, index: i + 1 }) + '（' + mode + '）', type, skip);
    }
    add('source', '暂不编排（不执行）', 'unused');
    const first = plan.blocks.findIndex(b => !jobBlockSkipped(b));
    select.value = first >= 0 ? 'block:' + plan.blocks[first].id : 'source';
    select.dataset.chainType = types[first] || 'unused';
    select.onchange = () => {
        select.dataset.chainType = types[plan.blocks.findIndex(b => select.value === 'block:' + b.id)] || 'unused';
        const tip = document.getElementById(prefix + 'Inserted');
        if (tip) tip.textContent = '';
        if (prefix === 'mp') jobRefreshMoreInserted();
    };
}

function jobRenderGenTarget() {
    jobRenderChainTarget('gp');
    const tip = document.getElementById('gpInserted');
    if (tip) tip.textContent = '';
}

function jobCloseGenPicker() {
    const modal = document.getElementById('genPicker');
    if (modal) modal.classList.remove('gp-open');
}

// 动作和执行位置必须在首次重绘前一起写入，保证连续插入同名动作也能分别移动、撤销。
function jobAppendGenericAction(prefix, seg, name) {
    const t = jobTables[currentTable];
    const boss = jobIsBossBoard(), board = boss ? boardLate : boardEarly;
    const plan = jobBlockPlan(t, board, boss);
    const target = document.getElementById(prefix + 'Block')?.value;
    const tip = document.getElementById(prefix + 'Inserted');
    const block = plan.blocks.find(b => !jobBlockSkipped(b) && 'block:' + b.id === target);
    if (!block && target !== 'source') {
        if (tip) tip.textContent = '请选择可用的链条，或选择暂不编排。';
        return;
    }
    if (block) {
        seg.blockRef = jobBlockRefOf(seg);
        block.actions.push({ ref: seg.blockRef, freq: 'all', every: 1 });
    }
    // 先确定插入前的执行计划，避免新增动作被旧作业的自动补全重复计入。
    jobSetBlockPlan(t, boss, plan, board);
    const field = jobChainField('once', board, boss);
    if (!Array.isArray(t[field])) t[field] = [];
    t[field].push(seg);
    jobRenderSeqChains();
    // 模型：GPT-6，思考强度：未知
    // 给空的末尾循环添加第一步后，棋盘摘要也要从收尾切换为一直循环。
    if (block && block === plan.blocks[plan.blocks.length - 1] && block.loop && block.rule === 'forever') {
        jobRenderEndParams();
    }
    jobRefreshGenCounts();
    jobSaveLocal();
    const text = block ? '已加入「' + block.name + '」末尾' : '已加入未编排，可在种植顺序中指定链条';
    setStatus('「' + name + '」' + text);
    if (prefix === 'mp') jobRefreshMoreInserted(text);
    else if (tip) tip.textContent = text;
}

// 棋盘与种植顺序新建动作共用默认值和 DSL 快照，旧动作仍按存档读取。
function jobGenericSegment(ga) {
    const seg = { key: JOB_GA_PREFIX + ga.id, ga: ga.id, ...jobDefParamsPatch(ga) };
    if (ga.comboWatchOff) seg.comboWatch = false;
    if (typeof jobActionDslFields === 'function') Object.assign(seg, jobActionDslFields(ga));
    return seg;
}

// 确认插入：把通用动作段追加到目标链的末尾
//
// ★ 优化2：**不关闭弹窗**，可以反复点击「确认插入」连续添加同一个动作。
//   只有「取消 / ✕ / 点遮罩 / Esc」才关闭。所以状态栏也要提示当前累计次数。
function jobConfirmGenPicker() {
    const modal = document.getElementById('genPicker');
    if (!modal) return;
    const gaId = modal.dataset.ga;
    const ga = jobGenericActionById(gaId);
    if (!ga) { jobCloseGenPicker(); return; }

    const t = jobTables[currentTable];
    if (!t) { jobCloseGenPicker(); return; }

    // ★ 使用神器：插入时【快照】当前阵容的有效神器（boss 棋盘取 boss 神器）。
    //   体型取神器板块点进来的那个（jobArtifactInsertBody），兜底板块的选中值。
    //   快照进段后不回流 —— 之后改神器板块不影响老段。
    if (ga.id === 'artifact') {
        const isB = jobIsBossBoard();
        const aName = (isB && t.bossArtifact) ? t.bossArtifact : t.artifact;
        const aObj = (typeof jobArtifactOf === 'function') ? jobArtifactOf(aName) : null;
        if (!aName || !aObj) {
            setStatus('⚠️ 当前' + (isB ? 'boss ' : '') + '阵容没有配置神器——先在右侧「神器」板块选一个');
            return;
        }
        const segA = { key: JOB_GA_PREFIX + ga.id, ga: ga.id, artName: aName, artType: aObj.type || 'click' };
        if (segA.artType === 'special') {
            const bodyKey = (typeof jobArtifactInsertBody !== 'undefined' && jobArtifactInsertBody)
                || (isB && t.bossArtifactBody) || t.artifactBody || 'mid';
            segA.artBody = bodyKey;
            // ★ 2026-12-10：把「完整 DSL」快照进段 —— 之后改 JSON 不影响老段。
            //   dsl.py 见到 artDsl 就原样执行；没有就回退旧的硬编码逻辑。
            if (typeof jobArtifactDsl === 'function') {
                const ad = jobArtifactDsl(aObj, bodyKey);
                if (ad) segA.artDsl = ad;
            }
        }
        const summary = typeof jobArtifactSummary === 'function' ? '·' + jobArtifactSummary(segA) : '';
        jobAppendGenericAction('gp', segA, ga.name + summary);
    } else {
        jobAppendGenericAction('gp', jobGenericSegment(ga), ga.name);
    }
}

// 只统计链条中已编排的步骤，同一个动作被复用时各位置分别计数。
function jobRefreshGenCounts() {
    const t = jobTables[currentTable];
    if (!t || typeof jobBlockLocations !== 'function') return;
    for (const hostId of ['genActions', 'genActionsBoss']) {
        const box = document.getElementById(hostId);
        if (!box) continue;
        const buttons = box.querySelectorAll('.gen-act');
        if (!buttons.length) continue;
        const boss = hostId === 'genActionsBoss', board = boss ? boardLate : boardEarly;
        const positions = jobBlockLocations(t, board, boss);
        const counts = new Map();
        for (const entry of jobBlockCatalog(t, board, boss)) {
            const id = entry.seg.action;
            if (id) counts.set(id, (counts.get(id) || 0) + (positions.get(entry.ref)?.length || 0));
        }
        for (const btn of buttons) {
            const wrap = btn.querySelector('.ga-counts');
            if (!wrap) continue;
            const n = counts.get(btn.dataset.ga) || 0;
            wrap.textContent = n ? n + ' 步' : '';
            wrap.title = '已编排 ' + n + ' 步';
            wrap.style.display = n ? '' : 'none';
        }
    }
}

// ============================================================
// 渲染棋盘右侧的动作按钮组
//   · 拆成 Into(hostId)，普通关 / boss 关两个容器都能渲染
// ============================================================
function jobRenderGenActionsInto(hostId) {
    const box = document.getElementById(hostId);
    if (!box) return;
    box.innerHTML = '';

    const title = document.createElement('div');
    title.className = 'ga-title';
    title.textContent = '通用动作';
    box.appendChild(title);

    // 防御：万一 JOB_GENERIC_ACTIONS 未定义 / 为空，显式提示，别静默失败
    const list = (typeof JOB_GENERIC_ACTIONS !== 'undefined' && Array.isArray(JOB_GENERIC_ACTIONS))
        ? JOB_GENERIC_ACTIONS : [];
    if (!list.length) {
        const hint = document.createElement('div');
        hint.className = 'ga-empty';
        hint.textContent = '（无通用动作定义）';
        box.appendChild(hint);
        return;
    }

    const t = jobTables[currentTable];

    list.forEach(function (ga) {
        const btn = document.createElement('button');
        btn.className = 'gen-act';
        btn.type = 'button';
        btn.dataset.ga = ga.id;                 // 供 jobRefreshGenCounts 定位
        btn.title = (ga.desc || ga.name) + '（点击插入顺序链）';

        const ico = document.createElement('span');
        ico.className = 'ga-ico';
        jobAppendIconImg(ico, ga.img, { cls: 'ga-ico-img', size: 56, alt: ga.name, fallbackText: ga.icon || '⚡' });
        btn.appendChild(ico);

        const nm = document.createElement('span');
        nm.className = 'ga-name';
        nm.textContent = ga.name || ga.id;
        btn.appendChild(nm);

        const counts = document.createElement('span');
        counts.className = 'ga-counts';
        counts.style.display = 'none';
        btn.appendChild(counts);

        btn.addEventListener('click', function () { jobOpenGenPicker(ga.id); });
        box.appendChild(btn);
    });

    // 首次填充次数角标
    jobRefreshGenCounts();

    // ★ 「更多动作」按钮 -> 先打开动作列表（#moreList），选完再进参数弹窗
    const more = document.createElement('button');
    more.className = 'gen-act gen-act-more';
    more.type = 'button';
    more.title = '更多动作（点击选择要插入的动作）';
    const mIco = document.createElement('span');
    mIco.className = 'ga-ico';
    mIco.textContent = '＋';
    more.appendChild(mIco);
    const mNm = document.createElement('span');
    mNm.className = 'ga-name';
    mNm.textContent = '更多';
    more.appendChild(mNm);
    more.addEventListener('click', function () { jobOpenMoreList(); });
    box.appendChild(more);
}

// 对外入口：一次把两个棋盘都渲染
function jobRenderGenActions() {
    jobRenderGenActionsInto('genActions');      // 普通关
    jobRenderGenActionsInto('genActionsBoss');  // boss 关
}

// ============================================================
// 绑定弹窗内的事件（初始化时调一次）
//   · 用 flag 防止重复绑定（29 里可能也会调）
// ============================================================
let jobGenPickerBound = false;

function jobBindGenPicker() {
    if (jobGenPickerBound) return;
    const modal = document.getElementById('genPicker');
    if (!modal) return;

    const close = document.getElementById('gpClose');
    if (close) close.addEventListener('click', jobCloseGenPicker);

    const cancel = document.getElementById('gpCancel');
    if (cancel) cancel.addEventListener('click', jobCloseGenPicker);

    const ok = document.getElementById('gpOk');
    if (ok) ok.addEventListener('click', jobConfirmGenPicker);

    // 点击遮罩关闭
    modal.addEventListener('click', function (e) {
        if (e.target === modal) jobCloseGenPicker();
    });

    document.addEventListener('keydown', function (e) {
        if (e.key === 'Escape') jobCloseGenPicker();
    });

    jobGenPickerBound = true;
}

// ============================================================
// 「更多」动作 —— 两级弹窗
//
//   第一级 #moreList   ：列出 JOB_MORE_ACTIONS 里的动作，选一个
//   第二级 #morePicker ：按该动作的 params 声明自动渲染参数，再选链并插入
//
//   ★ 扩展方式：往 JOB_MORE_ACTIONS 里加一个动作定义（含 params）即可，
//     列表和参数 UI 都会自动出来，**本文件的弹窗代码不需要改**。
//
//   段形状示例（切换形态）：{ key: 'ga:form', ga: 'form', slot: N, times: M }
// ============================================================

let jobMoreAction = null;        // 当前在第二级里编辑的动作定义
let jobMoreValues = {};          // 当前参数值 { slot: 1, times: 2 }

// ---- 第一级：动作列表 ----

function jobOpenMoreList() {
    const modal = document.getElementById('moreList');
    if (!modal) return;
    jobRenderMoreList();
    modal.classList.add('ml-open');
}

function jobRenderMoreList() {
    const box = document.getElementById('mlBody');
    if (!box) return;
    box.innerHTML = '';

    const list = (typeof JOB_MORE_ACTIONS !== 'undefined' && Array.isArray(JOB_MORE_ACTIONS))
        ? JOB_MORE_ACTIONS : [];

    if (!list.length) {
        const hint = document.createElement('div');
        hint.className = 'ml-empty';
        hint.textContent = '（暂无更多动作）';
        box.appendChild(hint);
        return;
    }

    list.forEach(function (ga) {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'ml-item';
        btn.title = '插入「' + (ga.name || ga.id) + '」';

        const ico = document.createElement('span');
        ico.className = 'ml-ico';
        jobAppendIconImg(ico, ga.img, {
            cls: 'ga-ico-img', size: 24, alt: ga.name,
            fallbackText: ga.icon || '⚡'
        });
        btn.appendChild(ico);

        const txt = document.createElement('div');
        txt.className = 'ml-txt';
        const nm = document.createElement('div');
        nm.className = 'ml-name';
        nm.textContent = ga.name || ga.id;
        txt.appendChild(nm);
        if (ga.desc) {
            const ds = document.createElement('div');
            ds.className = 'ml-desc';
            ds.textContent = ga.desc;
            txt.appendChild(ds);
        }
        btn.appendChild(txt);

        const go = document.createElement('span');
        go.className = 'ml-go';
        go.textContent = '›';
        btn.appendChild(go);

        btn.addEventListener('click', function () {
            jobCloseMoreList();
            // ★ 自定义动作走专属弹窗（坐标表键名挑选，params 系统表达不了）
            if (ga.id === 'custom' && typeof jobOpenCustomPicker === 'function') {
                jobOpenCustomPicker();
                return;
            }
            jobOpenMorePicker(ga.id);
        });
        box.appendChild(btn);
    });
}

function jobCloseMoreList() {
    const modal = document.getElementById('moreList');
    if (modal) modal.classList.remove('ml-open');
}

// ---- 第二级：参数 + 选链 ----

function jobOpenMorePicker(gaId) {
    const modal = document.getElementById('morePicker');
    if (!modal) return;

    const ga = gaId ? jobGenericActionById(gaId) : null;
    if (!ga) return;
    jobMoreAction = ga;

    // 参数初值：取各参数的 def
    jobMoreValues = {};
    jobActionParams(ga).forEach(function (p) {
        jobMoreValues[p.key] = (p.def === undefined || p.def === null) ? 0 : p.def;
    });

    const nm = document.getElementById('mpName');
    const desc = document.getElementById('mpDesc');
    const ico = document.getElementById('mpIco');
    if (ico) jobAppendIconImg(ico, ga.img, {
        cls: 'ga-ico-img', size: 28, alt: ga.name, fallbackText: ga.icon || '⚡'
    });
    if (nm) nm.textContent = ga.name || ga.id;
    if (desc) desc.textContent = ga.desc || '';

    jobRenderMoreParams();
    jobRenderMoreTarget();

    modal.classList.add('mp-open');
    if (jobActionTouchUI()) modal.querySelector('.mp-body').scrollTop = 0;
}

// ★ 参数区：完全按 ga.params 渲染 —— 这是「可扩展」的核心。
function jobRenderMoreParams() {
    const box = document.getElementById('mpParams');
    if (!box) return;
    box.innerHTML = '';

    const ga = jobMoreAction;
    const ps = jobActionParams(ga);
    if (!ps.length) return;

    ps.forEach(function (p) {
        const row = document.createElement('div');
        row.className = 'mp-param';

        const lab = document.createElement('span');
        lab.className = 'mp-param-label';
        lab.textContent = (p.label || p.key) + '：';
        row.appendChild(lab);

        const ctrl = jobBuildParamControl(p, jobMoreValues[p.key], {
            className: jobActionTouchUI() ? 'm-param-inp' : 'mp-param-inp',
            width: 68,
            onChange: function (v) { jobMoreValues[p.key] = v; jobRefreshMoreInserted(); },
            onEnter: function () { jobConfirmMorePicker(); }
        });
        row.appendChild(ctrl);

        // 范围提示（只在有上限时显示，避免噪音）
        if (p.max !== undefined && p.max !== null) {
            const hint = document.createElement('span');
            hint.className = 'mp-param-hint';
            hint.textContent = (p.min !== undefined ? p.min : 0) + ' - ' + p.max;
            row.appendChild(hint);
        }

        box.appendChild(row);
    });
}

function jobRenderMoreTarget() {
    jobRenderChainTarget('mp');
    jobRefreshMoreInserted();
}

function jobCloseMorePicker() {
    const modal = document.getElementById('morePicker');
    if (modal) modal.classList.remove('mp-open');
}

// 回显插入结果和参数提示
function jobRefreshMoreInserted(message) {
    const tip = document.getElementById('mpInserted');
    if (!tip) return;
    const ga = jobMoreAction;
    if (!ga) { tip.textContent = ''; return; }
    tip.textContent = [message, jobTimedWaveWarning(ga, jobMoreValues)].filter(Boolean).join(' · ');
}

// 确认插入：把段追加到目标链末尾
//   ★ 与 #genPicker 一致：不关弹窗，可连续插入。
function jobConfirmMorePicker() {
    const modal = document.getElementById('morePicker');
    if (!modal) return;

    const ga = jobMoreAction;
    if (!ga) { jobCloseMorePicker(); return; }

    const t = jobTables[currentTable];
    if (!t) { jobCloseMorePicker(); return; }

    const seg = jobGenericSegment(ga);
    jobApplyParamsToSeg(seg, ga, jobMoreValues);
    const summary = jobParamsSummary(ga, seg);
    jobAppendGenericAction('mp', seg, (ga.name || ga.id) + (summary ? '（' + summary + '）' : ''));
}

let jobMorePickerBound = false;

function jobBindMorePicker() {
    if (jobMorePickerBound) return;
    const modal = document.getElementById('morePicker');
    const list = document.getElementById('moreList');
    if (!modal && !list) return;

    // ---- 第一级 ----
    const mlClose = document.getElementById('mlClose');
    if (mlClose) mlClose.addEventListener('click', jobCloseMoreList);
    if (list) {
        list.addEventListener('click', function (e) {
            if (e.target === list) jobCloseMoreList();
        });
    }

    // ---- 第二级 ----
    const close = document.getElementById('mpClose');
    if (close) close.addEventListener('click', jobCloseMorePicker);

    const cancel = document.getElementById('mpCancel');
    if (cancel) cancel.addEventListener('click', jobCloseMorePicker);

    const back = document.getElementById('mpBack');
    if (back) back.addEventListener('click', function () {
        jobCloseMorePicker();
        jobOpenMoreList();
    });

    const ok = document.getElementById('mpOk');
    if (ok) ok.addEventListener('click', jobConfirmMorePicker);

    modal.addEventListener('click', function (e) {
        if (e.target === modal) jobCloseMorePicker();
    });

    // Esc：第二级开着就退回第一级，否则关掉列表
    document.addEventListener('keydown', function (e) {
        if (e.key !== 'Escape') return;
        if (modal.classList.contains('mp-open')) {
            jobCloseMorePicker();
            jobOpenMoreList();
        } else {
            jobCloseMoreList();
        }
    });

    jobMorePickerBound = true;
}

// ============================================================
// 自调用 + 自愈：任何时机被清空都能重新补上
// ============================================================
(function bootGenActions() {
    const HOSTS = ['genActions', 'genActionsBoss'];

    function tryRender(tag) {
        console.log('[gen-actions] render @', tag,
                    'readyState=', document.readyState,
                    'GA=', typeof window.JOB_GENERIC_ACTIONS);
        try { jobRenderGenActions(); }
        catch (e) { console.error('[gen-actions] 渲染失败:', e); }
        try { jobBindGenPicker(); }
        catch (e) { console.error('[gen-picker] 绑定失败:', e); }
        try { jobBindMorePicker(); }
        catch (e) { console.error('[more-picker] 绑定失败:', e); }
    }

    // ① 立即跑一次（脚本在 body 末尾，DOM 已就绪）
    tryRender('immediate');

    // ② DOMContentLoaded / load 各补一次（防止 29 稍后才初始化）
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', () => tryRender('DOMContentLoaded'));
    }
    window.addEventListener('load', () => tryRender('load'));

    // ③ 兜底延时，覆盖异步初始化
    setTimeout(() => tryRender('t+300ms'), 300);
    setTimeout(() => tryRender('t+1500ms'), 1500);

    // ④ ★关键：监听两个容器，一旦被清空（innerHTML='' 或子节点被删）
    //     就自动重画。防止 29 在晚些时候重建面板把按钮冲掉。
    HOSTS.forEach(function (id) {
        const box = document.getElementById(id);
        if (!box) { console.warn('[gen-actions] 容器不存在:', id); return; }

        const obs = new MutationObserver(function () {
            // ★ 注册表没加载到（GA 未定义，如 07 被网络拦截）时别重画：
            //   画出来的「（无通用动作定义）」提示里没有 .gen-act，
            //   会再次命中下面的检查 -> 自触发死循环刷屏。
            if (typeof JOB_GENERIC_ACTIONS === 'undefined'
                || !Array.isArray(JOB_GENERIC_ACTIONS) || !JOB_GENERIC_ACTIONS.length) return;
            // 只关心"里面没有 .gen-act 按钮"的情况，避免自己重画时死循环
            if (!box.querySelector('.gen-act')) {
                console.warn('[gen-actions] 检测到', id, '被清空，自动重绘');
                try { jobRenderGenActionsInto(id); }
                catch (e) { console.error('[gen-actions] 重绘失败:', e); }
            }
        });
        obs.observe(box, { childList: true, subtree: false });
    });
})();

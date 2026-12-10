// ============================================================
// ★★★ 动作清单外置（static/data/action/）—— 2026-12-10 用户要求 ★★★
// ------------------------------------------------------------
//   用户原话：「我新建了这个 static/data/action，希望可以读取这个数据来构造作业集，
//              例如链条动作，直接读取这里面的来放进去」
//
//   两个文件、两套注册表，各管一半：
//
//     data/action/board.json    -> 落子动作（摆在棋盘上的：喂豆/铲子/点击格子…）
//                                  注册进 15-board-actions.js 的 JOB_BOARD_ACTIONS
//     data/action/generic.json  -> 通用动作（直接插进链的：点波/切换形态/滑飞弹…）
//                                  注册进 24-jobset-fields.js 的 JOB_ALL_GENERIC_ACTIONS
//                                  （「更多」弹窗那份 JOB_MORE_ACTIONS 也一起同步）
//
//   ★ 为什么可以「直接读进来就能用」：
//     本仓所有动作相关的能力（左侧按钮 / 更多弹窗 / 棋盘落子 / 链段导出 /
//     W/S 循环 / slotModes 默认值 / 存档重载）都是**遍历注册表**实现的，
//     没有一个地方写死了动作名单。所以往注册表里 push 一条，全部自动跟随。
//     （16-jobset-reserved.js 早就是靠 push 登记预留动作的，本文件同款。）
//
//   ★ 为什么是异步：静态资源没有服务端模板注入，只能 fetch。
//     到达后**重新渲染**左侧按钮区与「更多」弹窗（若已渲染过）。
//     在此之前界面按 15/24 里写死的内置动作工作（不影响已有功能）。
//
//   ★ 校验（宽进严出，跟 mech.json 一个策略）：
//     单条坏数据只丢那一条并 console.warn，绝不 throw、不影响其余动作。
//     重点拦三类「静默错」：
//       ① dslType 是 agent 不认的值 —— 运行时会被跳过（等于没执行）
//       ② armedNo 撞号或 <9 —— W/S 会选到别的动作
//       ③ id 重复 —— 后面那条永远不生效
// ============================================================

const JOB_ACTION_DIR = '/static/data/action/';

// agent（agent/jobset/compile.py 的 chain_dsl 起点分支）认的落子动作 dslType
//   ★ 这个清单必须与 compile.py 同步；改 Python 支持了新类型，这里也要加。
//     （feed/shovel/artifactswipe 有起点；tap 无起点 = 点格子；plant 是植物槽专用）
//   ★ 2026-12-10 晚起，落子动作**真正决定执行**的是 dsl / dslTemplate 两个字段
//     （见 15-board-actions.js 的内置定义）；dslType 只在「没有 DSL 规格」时兜底。
const JOB_DSL_TYPES_OK = ['plant', 'feed', 'shovel', 'tap', 'artifactswipe'];

// agent（agent/jobset/dsl.py 的 generic_dsl）已经实现的通用动作 id
//   ★ 不在这张表里的 id：界面能加，但运行时编译只会「记 missing 并告警」，
//     不会乱点 —— 所以这里只 warn 提示，不拒绝加载。
const JOB_GENERIC_IDS_KNOWN = [
    'wave', 'bean', 'speed', 'timed_wave', 'form', 'missile', 'artifact', 'custom', 'wait'
];

// ★ 2026-12-10 晚：动作定义里允许的 DSL 字段（名字本身说明性质）
//   dsl          完整串，无占位符 —— 原样就是运行时执行的动作，可直接粘去调试
//   dslTemplate  模板 —— 带界面参数的动作才用，{名字} 是 params 里的 key
//   repeatParam  做几次由哪个参数决定
//   dslPick      dslTemplate 写成查找表时，拿哪个字段的值当键
const JOB_DSL_FIELDS = ['dsl', 'dslTemplate', 'repeatParam', 'dslPick'];

// 从动作定义里挑出 DSL 相关字段（原样带上，不做转换 —— 唯一真源是 JSON）
function jobActionDslFields(a) {
    const out = {};
    JOB_DSL_FIELDS.forEach(function (k) {
        if (a && a[k] !== undefined && a[k] !== null) out[k] = a[k];
    });
    return out;
}

let jobActionLoaded = false;

// ------------------------------------------------------------
// 落子动作：校验 + 注册进 JOB_BOARD_ACTIONS
// ------------------------------------------------------------
function jobApplyBoardActions(raw) {
    if (!raw || typeof raw !== 'object' || !Array.isArray(raw.actions)) {
        console.warn('[action] board.json 缺 actions 数组');
        return 0;
    }
    if (typeof JOB_BOARD_ACTIONS === 'undefined' || !Array.isArray(JOB_BOARD_ACTIONS)) {
        console.warn('[action] JOB_BOARD_ACTIONS 没加载（15 应该最先加载），跳过落子动作');
        return 0;
    }
    let added = 0;
    raw.actions.forEach(function (a) {
        if (!a || typeof a !== 'object') return;
        const id = String(a.id || '').trim();
        const name = String(a.name || '').trim();
        if (!id || !name) {
            console.warn('[action] board 有一条缺 id 或 name，已跳过：' + JSON.stringify(a));
            return;
        }
        // 已存在（内置优先 / 重复定义）-> 保留先来的
        if (JOB_BOARD_ACTIONS.some(function (x) { return x && x.id === id; })) {
            console.warn('[action] board 动作 id「' + id + '」已存在，JSON 这条被忽略（内置优先）');
            return;
        }
        const dslType = String(a.dslType || '').trim();
        if (JOB_DSL_TYPES_OK.indexOf(dslType) === -1) {
            console.warn('[action] board 动作「' + id + '」的 dslType「' + dslType
                + '」agent 认不出（只认 ' + JOB_DSL_TYPES_OK.join(' / ') + '）'
                + ' —— 落子能放、导出也有，但**运行时会被跳过**。要先在 compile.py 支持它。');
            // 仍然加载：让用户能在界面上配出来，但上面已明确警告
        }
        const armedNo = parseInt(a.armedNo, 10);
        if (!Number.isFinite(armedNo) || armedNo < 9) {
            console.warn('[action] board 动作「' + id + '」armedNo 必须是 ≥9 的整数，已跳过');
            return;
        }
        if (JOB_BOARD_ACTIONS.some(function (x) { return x && x.armedNo === armedNo; })) {
            console.warn('[action] board 动作「' + id + '」armedNo=' + armedNo
                + ' 与已有动作撞号（W/S 会选错），已跳过');
            return;
        }
        JOB_BOARD_ACTIONS.push({
            id: id,
            name: name,
            desc: String(a.desc || ''),
            icon: String(a.icon || ''),
            imgKey: (typeof a.imgKey === 'string') ? a.imgKey : '',
            img: (typeof a.img === 'string') ? a.img : '',
            color: (typeof a.color === 'string') ? a.color : '',
            armedNo: armedNo,
            dslType: dslType,
            // ★ 2026-12-10 晚：DSL 规格（dsl / dslTemplate / repeatParam / dslPick）
            //   —— 必须带上，否则 27f 导出时读不到，compile.py 就退回硬编码
            //   （等于 JSON 白写了）。
            ...jobActionDslFields(a),
            from: (typeof a.from === 'string') ? a.from : '',
            builtin: a.builtin === true,
            inMore: a.inMore !== false,     // 缺省 = 进「更多」
            fromJson: true
        });
        added++;
    });
    return added;
}

// ------------------------------------------------------------
// 通用动作：校验 + **整体重建** 三个数组
//
//   ★ 2026-12-10 改（用户要求「所有动作都搬过去」）：
//     现在 generic.json 是**唯一真源**，24 里只剩空壳。
//     所以这里不是 push，而是按 JSON **重建**：
//       JOB_ALL_GENERIC_ACTIONS  = 全部（含 hidden 的「等待」）
//       JOB_GENERIC_ACTIONS      = button:true 的（棋盘右侧按钮组）
//       JOB_MORE_ACTIONS         = inMore:true 的（「更多」弹窗）
//     并且把定义**原地拷进** 24 里那几个具名变量（JOB_FORM_ACTION 等），
//     因为 27a/27b/30 等地方按变量名直接读它们的 params ——
//     原地改（不换引用）才能让那些地方看到新值。
// ------------------------------------------------------------
function jobApplyGenericActions(raw) {
    if (!raw || typeof raw !== 'object' || !Array.isArray(raw.actions)) {
        console.warn('[action] generic.json 缺 actions 数组');
        return 0;
    }
    if (typeof JOB_ALL_GENERIC_ACTIONS === 'undefined' || !Array.isArray(JOB_ALL_GENERIC_ACTIONS)) {
        console.warn('[action] JOB_ALL_GENERIC_ACTIONS 没加载，跳过通用动作');
        return 0;
    }
    // 24 里那几个具名变量（按 id 索引），重建时要原地填
    const named = {
        form: (typeof JOB_FORM_ACTION !== 'undefined') ? JOB_FORM_ACTION : null,
        custom: (typeof JOB_CUSTOM_ACTION !== 'undefined') ? JOB_CUSTOM_ACTION : null,
        artifact: (typeof JOB_ARTIFACT_ACTION !== 'undefined') ? JOB_ARTIFACT_ACTION : null,
        missile: (typeof JOB_MISSILE_ACTION !== 'undefined') ? JOB_MISSILE_ACTION : null,
        timed_wave: (typeof JOB_TIMED_WAVE_ACTION !== 'undefined') ? JOB_TIMED_WAVE_ACTION : null,
        wait: (typeof JOB_WAIT_ACTION !== 'undefined') ? JOB_WAIT_ACTION : null
    };

    const all = [];
    const buttons = [];
    const more = [];
    const seen = {};
    let bad = 0;

    raw.actions.forEach(function (a) {
        if (!a || typeof a !== 'object') return;
        const id = String(a.id || '').trim();
        const name = String(a.name || '').trim();
        if (!id || !name) {
            console.warn('[action] generic 有一条缺 id 或 name，已跳过');
            bad++;
            return;
        }
        if (seen[id]) {
            console.warn('[action] generic 动作 id「' + id + '」重复，后一条已跳过');
            bad++;
            return;
        }
        seen[id] = 1;
        if (JOB_GENERIC_IDS_KNOWN.indexOf(id) === -1) {
            console.warn('[action] generic 动作「' + id + '」agent 还没有对应编译分支'
                + '（dsl.py 目前支持 ' + JOB_GENERIC_IDS_KNOWN.join(' / ') + '）'
                + ' —— 界面能加，但运行时只会告警「预留」不会执行。');
        }
        const def = {
            id: id,
            name: name,
            icon: String(a.icon || ''),
            img: (typeof a.img === 'string') ? a.img : '',
            desc: String(a.desc || ''),
            params: Array.isArray(a.params) ? a.params : [],
            // ★ 2026-12-10 晚：DSL 规格（dsl / dslTemplate / repeatParam / dslPick）
            //   —— 插入链时会被快照进段（见 30-jobset-generic.js），
            //   agent 端 dsl.py 见到就按它编译。
            ...jobActionDslFields(a)
        };
        // 行为开关（会被别处按字段名读，别丢）
        if (a.comboWatchOff === true) def.comboWatchOff = true;
        if (a.customPicker === true) def.customPicker = true;
        // 具名变量原地填（保持引用不变，27a/27b/30 读到的就是新值）
        if (named[id]) {
            Object.keys(def).forEach(function (k) { named[id][k] = def[k]; });
            if (id === 'wait') {
                // 「等待」额外维护两个老字段：hasMs / defaultMs（从 params 推导）
                const msP = def.params.filter(function (p) { return p && p.key === 'ms'; })[0];
                named[id].hasMs = true;
                named[id].defaultMs = (msP && msP.def !== undefined) ? msP.def : 1000;
            }
            // 用**同名变量本身**当数组元素，别用新对象 —— 别处可能还存着它的引用
            all.push(named[id]);
        } else {
            all.push(def);
        }
        if (a.button === true) buttons.push(all[all.length - 1]);
        if (a.inMore === true && a.hidden !== true) more.push(all[all.length - 1]);
    });

    // 整体替换三个数组（不是 push —— 重复加载也不会叠加）
    JOB_ALL_GENERIC_ACTIONS.length = 0;
    all.forEach(function (d) { JOB_ALL_GENERIC_ACTIONS.push(d); });
    if (typeof JOB_GENERIC_ACTIONS !== 'undefined' && Array.isArray(JOB_GENERIC_ACTIONS)) {
        JOB_GENERIC_ACTIONS.length = 0;
        buttons.forEach(function (d) { JOB_GENERIC_ACTIONS.push(d); });
    }
    if (typeof JOB_MORE_ACTIONS !== 'undefined' && Array.isArray(JOB_MORE_ACTIONS)) {
        JOB_MORE_ACTIONS.length = 0;
        more.forEach(function (d) { JOB_MORE_ACTIONS.push(d); });
    }
    console.log('[action] 通用动作：共 ' + all.length + ' 条（按钮组 ' + buttons.length
        + ' / 更多 ' + more.length + '）' + (bad ? ('，跳过 ' + bad + ' 条坏数据') : ''));
    return all.length;
}

// ------------------------------------------------------------
// 读两个文件；到达后补画（左侧按钮区 / 更多弹窗）
//   ★ 补画是必须的：首屏渲染早于 fetch，那时 JSON 动作还不在注册表里。
// ------------------------------------------------------------
function jobLoadActions() {
    if (typeof fetch !== 'function') return Promise.resolve(false);
    const getJSON = function (name) {
        return fetch(JOB_ACTION_DIR + name, { cache: 'no-store' })
            .then(function (r) {
                if (!r.ok) throw new Error('HTTP ' + r.status);
                return r.json();
            });
    };
    const pBoard = getJSON('board.json').then(function (raw) {
        const n = jobApplyBoardActions(raw);
        console.log('[action] 落子动作已加载：+' + n + ' 条');
        return n;
    }).catch(function (e) {
        console.warn('[action] board.json 加载失败', e);
        return 0;
    });
    const pGene = getJSON('generic.json').then(function (raw) {
        const n = jobApplyGenericActions(raw);
        console.log('[action] 通用动作已加载：+' + n + ' 条');
        return n;
    }).catch(function (e) {
        console.warn('[action] generic.json 加载失败', e);
        return 0;
    });
    return Promise.all([pBoard, pGene]).then(function (res) {
        jobActionLoaded = true;
        // 到达后补画：动作名单影响「左侧落子按钮区」和「更多」弹窗
        try {
            if (typeof jobRenderSlots === 'function') jobRenderSlots();
        } catch (e) { console.warn('[action] 补画左侧按钮区失败', e); }
        return res[0] + res[1] > 0;
    });
}

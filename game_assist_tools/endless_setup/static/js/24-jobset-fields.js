
// ============================================================
// 普通关 / boss 关 的配置字段映射
//
// ★ 需求：boss 关的组合动作配置（链条顺序、动作后等待、槽位形态）
//   必须与普通关**完全独立** —— 除了槽位植物（slots/lineup）共用。
//
//   普通关（boardEarly）用：slotOrder / loopOrder / endOrder / waitAfter / slotModes
//   boss 关（boardLate） 用：bossSlotOrder / bossLoopOrder / bossEndOrder /
//                            bossWaitAfter / bossSlotModes
//
//   旧数据没有 boss* 字段 —— 按用户要求**不自动拷贝**，boss 关直接等结算
//   （即 boss 链为空 -> 只跑「继续挑战」识别，不做任何种植）。
//
//   ★ 三条链：
//     once（单次链）—— 开局先执行一遍
//     loop（循环链）—— 之后反复执行
//     end （收尾链）—— 检测到最后一波时执行一次，然后等结算
// ============================================================
const JOB_FIELD_MAP = {
    once: { normal: 'slotOrder', boss: 'bossSlotOrder' },
    loop: { normal: 'loopOrder', boss: 'bossLoopOrder' },
    end:  { normal: 'endOrder',  boss: 'bossEndOrder' },
    wait: { normal: 'waitAfter', boss: 'bossWaitAfter' },
    modes: { normal: 'slotModes', boss: 'bossSlotModes' }
};

// 三条链的显示名与图标
const JOB_CHAIN_META = {
    once: { label: '单次链（先执行一遍）',      short: '单次链', icon: '1️⃣' },
    loop: { label: '循环链（反复执行）',        short: '循环链', icon: '🔁' },
    end:  { label: '收尾链（最后一波执行一次）', short: '收尾链', icon: '🚩' }
};

// 槽位形态：once（单次）/ loop（循环）/ end（收尾）
const JOB_SLOT_MODES = ['once', 'loop', 'end'];

function jobActionTouchUI() {
    return typeof document !== 'undefined' && !!document.body?.classList?.contains('m-app');
}

// ============================================================
// UI 图标资源（原先用 emoji，现改为 button/ 下的 .webp 图片）
//   集中定义，避免到处写死路径。
// ============================================================
const JOB_UI_IMG = {
    feed:   'static/button/能量豆绿底.webp',   // 喂豆（绿底能量豆）
    bean:   'static/button/能量豆白色.webp',   // 捡豆（白色能量豆）
    wave:   'static/button/下一波.webp',       // 点波
    speed:  'static/button/二倍速.webp',       // 加速
    shovel: 'static/button/铲子.webp',         // 铲子
    tapcell:'static/button/点击格子.webp'      // 点击格子（落子动作）
};

// ============================================================
// 通用动作（不需要格子，直接插进顺序链）
//
//   · 放在棋盘右侧的按钮组里，点一下弹窗确认插入哪条链。
//   · 存进链里的是 key = 'ga:<id>' 的段（没有格子、没有落点）。
//   · 点波 / 捡豆 / 加速。
//
// ★ 「等待」不在这个按钮组里 —— 用户要求把它从通用动作按钮里删掉。
//   等待改为：**任何一步（植物或通用动作）旁边的 ⏱ 按钮**，
//   点一下就在这一步**下面插入一个独立的等待块**。
//   所以等待仍然是合法的链段（见 JOB_WAIT_ACTION），只是不能从
//   通用动作按钮组直接插。
// ============================================================
// ★ 2026-12-10：全部通用动作定义**搬进 static/data/action/generic.json**
//   （用户要求「所有动作都搬过去，方便以后调试」）。
//   这里是**空数组**，由 52-jobset-actions.js 的 jobLoadActions() 异步填充。
//   ⚠️ 为什么用 let 而不是 const：要能在加载后整体替换（数据到达前是空的）。
//   ⚠️ 不要在这里再写动作定义（会和 JSON 打架，且门禁 §8b 只查 JSON）。
const JOB_GENERIC_ACTION_IDS_BUILTIN = ['wave', 'bean', 'speed'];
let JOB_GENERIC_ACTIONS = [];

// ★ 「使用神器」：单独链路（不进按钮组/更多列表 —— 从神器板块的体型图标进，
//   见 35-jobset-artifact.js；这里保留定义是为了 jobGenericActionOfKey /
//   指纹 / chip 渲染认得 ga:artifact 段）。
//   插入时【快照】当前阵容表的神器与体型：
//     段形状 { key:'ga:artifact', ga:'artifact', artName:'葫芦神器',
//              artType:'click|swipe|hold|special',
//              artBody:'small|mid|big'(葫芦) | 'capture|print'(相机，2026-10-25) }
//   编译（dsl.py）按快照翻坐标：click/hold -> 点/长按「神器_初始化_神器位置」；
//     special(葫芦) -> 点神器位置 + 点「神器_初始化_葫芦X体型」；
//     special(相机) 拍照 -> 点神器位置 + 点「相机复制」；
//     special(相机) 打印 -> 点神器位置 + 点「相机粘贴」 + sleep0.5 + 点「相机粘贴」。
// ★ 2026-12-10：定义已搬进 static/data/action/generic.json（id='artifact'）。
let JOB_ARTIFACT_ACTION = { id: 'artifact', name: '使用神器', icon: '🏺', img: '', desc: '', params: [] };

// 使用神器段的字段白名单（四处维护点统一走这里，与 JOB_CUSTOM_FIELDS 同款）
//   ★ 2026-12-10 追加 artDsl / artBodyCoord：
//     special 类神器的执行序列由 data/artifact.json 的 bodies[*].dsl 决定
//     （**完整可粘的 custom_action_param 字符串**，不是模板），插入链时快照进段。
//     dsl.py 见到 artDsl 就原样执行，没有就回退旧的硬编码（老作业集零影响）。
//   ⚠️ 字段名必须同步进 JOB_ARTIFACT_FIELDS，否则 jobCopyArtifactFields 不会搬它们，
//      存盘/拖链/重载时会**静默丢失**（表现：运行时又退回硬编码逻辑）。
const JOB_ARTIFACT_FIELDS = ['artName', 'artType', 'artBody', 'artDsl', 'artBodyCoord'];
function jobCopyArtifactFields(src, dst) {
    if (!src || !dst) return dst;
    JOB_ARTIFACT_FIELDS.forEach(function (k) {
        if (src[k] === undefined || src[k] === null) return;
        // ★ 数组型字段（如自定义动作的 pairs）要**复制**，否则两个段共享同一个
        //   数组对象，改一个会连锁改另一个（同 jobCopyCustomFields 的处理）。
        //   artDsl / artBodyCoord 是字符串，直接赋值即可。
        dst[k] = Array.isArray(src[k]) ? src[k].slice() : src[k];
    });
    return dst;
}
// 使用神器段的可读摘要（chip / 状态栏用）
//   ★ 2026-12-10：体型中文名不再在这里写第二份 —— 走 35 的 jobArtBodyCn()
//     （数据源 = static/data/refs.json 的 artifactBodies，唯一真源）。
//     35 在 24 之后加载，但本函数是**调用时**才解析 jobArtBodyCn，所以没有 TDZ 问题；
//     万一 35 没加载（单文件测试），退化成显示英文 key，不会报错。
function jobArtifactSummary(seg) {
    if (!seg) return '';
    const nm = seg.artName || '?';
    if (seg.artType === 'special') {
        const body = (typeof jobArtBodyCn === 'function')
            ? jobArtBodyCn(seg.artBody)
            : (seg.artBody || '');
        return nm + '·' + body;
    }
    return nm;
}

// ★ 「切换形态」：不在棋盘右侧按钮组里，而是从末端「更多」按钮的弹窗插入。
//   它是一个**带参数**的通用动作（槽位 1-8 + 点击次数）。
//
// ★ 2026-12-10：定义已搬进 static/data/action/generic.json（id='form'）。
//   这里保留**同名变量**是因为 27a/27b 等地方按变量名直接读它的 params ——
//   改成空壳对象，jobLoadActions() 读到达后用 JSON 里那条**替换内容**（原地改，
//   不换引用，避免别处缓存的旧引用失效）。到达前 params 为空 = 界面少两行控件。
let JOB_FORM_ACTION = { id: 'form', name: '切换形态', icon: '🔄', img: '', desc: '', params: [] };

// ★ 2026-12-10：定义已搬进 static/data/action/generic.json（id='custom'）。
//   它有专属弹窗（33-jobset-custom.js 的 #customPicker），不走 params 声明系统
//   （参数系统是 int 型的，表达不了「键名下拉 + 动态手指数」），所以 params = []。
//
//   段形状：
//     { key:'ga:custom', ga:'custom', act:'click',                from:'键名' }
//     { key:'ga:custom', ga:'custom', act:'swipe', from:'键名', to:'键名', ms:600 }
//     { key:'ga:custom', ga:'custom', act:'hold',                 from:'键名', ms:800 }
//     { key:'ga:custom', ga:'custom', act:'multi', pairs:[['f1','t1'],['f2','t2']], ms:100 }
//
//   ★ 段字段的白名单维护点（新增字段时四处都要加，否则会被静默丢掉）：
//     23-jobset-end.js  jobGetChainOrder 的 ga 重建分支
//     27-jobset-board.js jobSegsToSteps / jobStepsToSegs / jobSegFingerprint
//     （uid 配对组键 jobCarryUids.grp 也要带上）
let JOB_CUSTOM_ACTION = { id: 'custom', name: '自定义动作', icon: '🎯', img: '', desc: '', params: [] };

// 自定义动作的可读摘要（chip / 状态栏用）
const JOB_CUSTOM_ACT_NAME = { click: '点击', swipe: '滑动', hold: '长按', multi: '多指' };
// 旧自定义动作缺少 ms 时，运行端 generic_dsl 使用 600ms。新建时的默认值由 33 显式写入。
function jobCustomMsValue(seg) {
    if (!seg || !['swipe', 'hold', 'multi'].includes(seg.act)) return jobMsValue(seg && seg.ms);
    return jobStepMsValue(seg.ms, 600);
}
function jobCustomSummary(seg) {
    if (!seg) return '';
    const act = JOB_CUSTOM_ACT_NAME[seg.act] || seg.act || '?';
    const tm = (Number(seg.times) > 1) ? ('×' + seg.times) : '';
    if (seg.act === 'click') return act + '·' + (seg.from || '?') + tm;
    if (seg.act === 'hold') return act + '·' + (seg.from || '?') + '·' + jobCustomMsValue(seg) + 'ms' + tm;
    if (seg.act === 'swipe') return act + '·' + (seg.from || '?') + '→' + (seg.to || '?') + '·' + jobCustomMsValue(seg) + 'ms' + tm;
    if (seg.act === 'multi') {
        const n = Array.isArray(seg.pairs) ? seg.pairs.length : 0;
        return act + '×' + n + '·' + jobCustomMsValue(seg) + 'ms' + tm;
    }
    return act;
}

// 自定义动作段字段的白名单拷贝（src -> dst）；四处维护点统一走这里
const JOB_CUSTOM_FIELDS = ['act', 'from', 'to', 'pairs', 'times'];   // ms 走公共 ms 通道
function jobCopyCustomFields(src, dst) {
    if (!src || !dst) return dst;
    JOB_CUSTOM_FIELDS.forEach(function (k) {
        if (src[k] === undefined || src[k] === null) return;
        dst[k] = (k === 'pairs' && Array.isArray(src[k]))
            ? src[k].map(function (p) { return Array.isArray(p) ? p.slice(0, 2) : p; })
            : src[k];
    });
    return dst;
}

// 自定义动作的身份串（指纹 / uid 组键用）：参数不同 = 不同动作
function jobCustomIdentity(s) {
    if (!s) return '';
    const pairs = Array.isArray(s.pairs) ? s.pairs.map(function (p) {
        return Array.isArray(p) ? p.join('>') : String(p);
    }).join(',') : '';
    return [s.act || '', s.from || '', s.to || '', pairs].join('|');
}

// ★ 「滑飞弹」：固定两点滑动（坐标表「滑飞弹点位1」->「滑飞弹点位2」）。
//   comboWatchOff = 插入时默认「原子连击」（连击中途不参与识别）。
//
// ★ 2026-12-10：定义已搬进 static/data/action/generic.json（id='missile'）。
//   ⚠️ comboWatchOff 这个**行为开关**由 JSON 提供，加载后原地填进这个对象。
let JOB_MISSILE_ACTION = { id: 'missile', name: '滑飞弹', icon: '🚀', img: '', desc: '', params: [] };

// ★ 2026-12-10：定义已搬进 static/data/action/generic.json（id='timed_wave'）。
//   ⚠️ 27a / 27b 会直接读 JOB_TIMED_WAVE_ACTION.params —— 所以保留这个变量名，
//      加载后原地填 params（不换引用）。
let JOB_TIMED_WAVE_ACTION = { id: 'timed_wave', name: '定时点波', icon: '🌊', img: '', desc: '', params: [] };

// 保存已设置的参数，以便在普通点波和定时点波之间切换时恢复。
function jobCopyWaveParams(src, dst) {
    JOB_TIMED_WAVE_ACTION.params.forEach(function (p) {
        if (src[p.key] != null) dst[p.key] = jobParamValue(src, p);
    });
}

// BatchSwipe 对原生定时点波有执行范围。保留输入值，其他执行模板不套用这组限制。
function jobTimedWaveWarning(action, values) {
    if (!action || (action.id !== 'timed_wave' && action.key !== 'ga:timed_wave')) return '';
    const spec = action.dsl || action.dslTemplate;
    if (spec && (typeof spec !== 'string' || !/^timed_wave:[^,]+,\{cps\},\{waveMs\}$/.test(spec.trim()))) return '';
    const limits = { cps: 100, waveMs: 600000 };
    const over = jobActionParams(JOB_TIMED_WAVE_ACTION).some(p => jobParamValue(values || action, p) > limits[p.key]);
    return over ? '⚠ 定时点波支持 1–100 CPS、1–600000 ms。超出范围可能无法按填写值执行。' : '';
}

// ============================================================
// ★ 可用动作汇总（2026-12-10 改：全部由 static/data/action/generic.json 填）
// ------------------------------------------------------------
//   三个数组的分工（**加载后由 jobLoadActions() 重建**，这里只给初值）：
//     JOB_GENERIC_ACTIONS     按钮组：棋盘右侧那排「点波/捡豆/加速」
//                              —— JSON 里 button:true 的
//     JOB_MORE_ACTIONS        「更多」弹窗：JSON 里 inMore:true 的
//     JOB_ALL_GENERIC_ACTIONS 全部（含没有界面入口的「等待」），
//                              jobGenericActionById 按它查定义
//
//   ★ 为什么用 let 而不是 const：数据到达前这些都是空的，
//     到了之后要**整体替换**（不是 push —— push 进空数组后再按 JSON 重建会重复）。
//   ★ 旧定义「新增动作就往 JOB_MORE_ACTIONS 里加一项」的约定**已失效**：
//     现在只有一份真源 = generic.json。
// ============================================================
let JOB_ALL_GENERIC_ACTIONS = [];
let JOB_MORE_ACTIONS = [];

// ============================================================
// ★ 「点击格子」—— 摆在棋盘上的落子动作（不是链上的通用动作）
//
//   与「切换形态」的区别：
//     · 切换形态 = 链上的通用动作（ga:form），没有格子
//     · 点击格子 = **棋盘落子**（key='tapcell'），落在哪个格子就点哪个格子
//
//   所以它需要：
//     · jobAllSlotKeys() 里有 'tapcell'（22-jobset-chain.js）
//     · 棋盘渲染认识它（27-jobset-board.js / 08-board-data.js）
//     · 链段导出时翻成 click:格子N_M（27-jobset-board.js）
//     · agent 端 dsl.py 的 chain_dsl 按 click 编译
//
//   ★ 它的定义（名称/图标/armedNo/dslType）**全部在 15-board-actions.js 的
//     注册表里** —— 本文件不再重复定义，避免两处不一致。
//     要改「点击格子」的任何展示信息，请去 15-board-actions.js。
// ============================================================

// ============================================================
// ★ 通用动作「参数」声明系统
// ------------------------------------------------------------
//   目的：新增一个带参数的通用动作时，**只改动作定义**即可 ——
//   弹窗 UI、chip 内联编辑、段字段存盘、导出 JSON 全部自动跟随。
//
//   参数项字段：
//     key     段上的字段名（如 'slot'），也是导出 JSON 的键
//     type    控件类型：'int'（数字框，默认）
//     label   弹窗里的标签文案
//     min/max 取值范围（UI 夹取 + 导出夹取都用它）
//     def     默认值（缺省/非法时回落）
//     prefix  显示在数值前的字（可选，如 '槽'）
//     suffix  显示在数值后的字（可选，如 '次'）
//     width   chip 里控件的宽度 px（可选，默认 34）
//
//   ★ 约定：**槽位类的参数请把 min 设成 1**（不要用夹取把越界退化成相邻值），
//     agent 端 dsl.py 对越界一律判无效，宁可不执行也不点错位置。
// ============================================================

// 取某个动作的参数声明（没有则返回空数组，调用方无需判空）
function jobActionParams(ga) {
    if (!ga || !Array.isArray(ga.params)) return [];
    return ga.params.filter(function (p) { return p && p.key; });
}

// 动作是否有参数
function jobActionHasParams(ga) {
    return jobActionParams(ga).length > 0;
}

// 把某个参数值夹到 [min, max]；非法/缺失时回落 def。
//   ★ 只在「有明确上限」时夹取（如次数）；槽位越界由 agent 端判无效。
//   ★ 2026-12-12：声明里**不写 max 就是没有上限**（用户要求「所有要填的都没有上限，
//     下限为 0」）。以前 cps 写死 max:100、waveMs 写死 max:600000，手写越界值
//     一打开 ⚙ 就被静默改小（第 5/6 条）。现在上限只由 agent 端写入时兜底，
//     编辑器照实显示，不再偷改用户数据。
function jobClampParam(p, v) {
    const def = (p.def === undefined || p.def === null) ? 0 : p.def;
    let n = parseInt(v, 10);
    if (!Number.isFinite(n)) n = def;
    if (p.min !== undefined && p.min !== null && n < p.min) n = p.min;
    if (p.max !== undefined && p.max !== null && n > p.max) n = p.max;
    return n;
}

// 从段上读出一个参数的当前值（缺失/非法 -> def）
function jobParamValue(seg, p) {
    if (!seg || !p) return p ? p.def : undefined;
    const raw = seg[p.key];
    if (raw === undefined || raw === null || raw === '') {
        return (p.def === undefined) ? null : p.def;
    }
    return jobClampParam(p, raw);
}

// 把一组参数值写成段字段（只写该动作声明的参数，不会塞进无关字段）
function jobApplyParamsToSeg(seg, ga, values) {
    if (!seg) return seg;
    jobActionParams(ga).forEach(function (p) {
        const v = (values && values[p.key] !== undefined) ? values[p.key] : jobParamValue(seg, p);
        if (v !== undefined && v !== null) seg[p.key] = jobClampParam(p, v);
    });
    return seg;
}

// 参数值的「身份串」—— 用于 jobStepId / 指纹 / uid 分组。
//   ★ 必须让「参数不同的两个段」得到不同的串，否则会撞成同一步。
function jobParamsIdentity(ga, seg) {
    const ps = jobActionParams(ga);
    if (!ps.length) return '';
    return ps.map(function (p) {
        const v = jobParamValue(seg, p);
        return (v === undefined || v === null) ? '' : (p.key.charAt(0) + v);
    }).join('');
}

// 参数的稳定键（用于 uid 分组配对：参数一样才算「同类动作」）
function jobParamsGroupKey(ga, seg) {
    const ps = jobActionParams(ga);
    if (!ps.length) return '';
    return ps.map(function (p) {
        const v = jobParamValue(seg, p);
        return p.key + '=' + ((v === undefined || v === null) ? '' : v);
    }).join('&');
}

// 参数的可读摘要（状态栏 / chip 用），如「槽3 丨 2次」
//   ★ 分隔符用「丨」（U+4E28，汉字竖笔）而不是「×」—— 用户要求的样式。
function jobParamsSummary(ga, seg) {
    const ps = jobActionParams(ga);
    if (!ps.length) return '';
    return ps.map(function (p) {
        const v = jobParamValue(seg, p);
        if (v === undefined || v === null) return '';
        return (p.prefix || '') + v + (p.suffix || '');
    }).filter(Boolean).join(' 丨 ');
}

// ============================================================
// ★ 参数控件工厂 —— 弹窗 与 chip 内联编辑 **共用同一套**。
//
//   jobBuildParamControl(p, value, opts)
//     p      参数声明（见 JOB_PARAM_TYPES 注释）
//     value  当前值
//     opts   { className, width, onChange(newValue), onEnter() }
//   返回一个 <input type="number">（当前只支持 int 型）。
//
//   ★ 两个必须记住的坑：
//     1) 全局 `input { width:100% }` 在 flex 行里会撑满整行，
//        把后面的勾选框 / ✕ 挤出 .seq-chain(overflow:hidden) 的可视区 ——
//        所以这里用内联样式锁死 width/min/max/flex-basis 四件套。
//     2) `type=number` 默认带上下箭头（spinner，约 16px）。用户要求删掉，
//        这里统一用内联样式关掉，避免哪天 CSS 类没加载上又冒出来。
// ============================================================
const JOB_PARAM_MIN_WIDTH = 26;

function jobBuildParamControl(p, value, opts) {
    opts = opts || {};
    const inp = document.createElement('input');
    inp.type = 'number';
    inp.className = opts.className || 'seq-param-input';
    inp.min = String(p.min !== undefined && p.min !== null ? p.min : 0);
    if (p.max !== undefined && p.max !== null) inp.max = String(p.max);
    inp.step = '1';
    inp.value = String(jobParamValue({ [p.key]: value }, p));
    inp.title = (p.label || p.key)
        + (p.max !== undefined && p.max !== null ? '（' + p.min + '-' + p.max + '）' : '');
    inp.draggable = false;

    // ★ 宽度四件套 + 关掉 spinner（内联，优先级最高，不依赖外部 CSS）
    const w = Math.max(JOB_PARAM_MIN_WIDTH, opts.width || p.width || JOB_PARAM_MIN_WIDTH);
    if (inp.className === 'm-param-inp') {
        inp.inputMode = 'numeric';
        inp.enterKeyHint = 'done';
        inp.setAttribute('aria-label', p.label || p.key);
    } else {
        inp.style.width = w + 'px';
        inp.style.minWidth = w + 'px';
        inp.style.maxWidth = w + 'px';
        inp.style.flex = '0 0 ' + w + 'px';
    }
    inp.style.textAlign = 'center';
    inp.style.appearance = 'textfield';
    inp.style.MozAppearance = 'textfield';
    inp.style.WebkitAppearance = 'none';

    // 阻止拖动/勾选被输入框吃掉
    inp.addEventListener('mousedown', function (e) { e.stopPropagation(); });
    inp.addEventListener('click', function (e) { e.stopPropagation(); });
    inp.addEventListener('change', function (e) {
        e.stopPropagation();
        const v = jobClampParam(p, inp.value);
        inp.value = String(v);
        if (opts.onChange) opts.onChange(v);
    });
    if (opts.onEnter) {
        inp.addEventListener('keydown', function (e) {
            if (e.key !== 'Enter') return;
            e.stopPropagation();
            // 安卓键盘的「完成」只提交当前输入。显式点击确认才插入，避免写入上一次的值。
            if (jobActionTouchUI() && inp.className === 'm-param-inp') {
                e.preventDefault();
                inp.blur();
            } else opts.onEnter();
        });
    }
    return inp;
}

// ★ 「等待」：不再是可插入的通用动作，但依然是合法的链段。
//   seg.ms = 毫秒数，导出成 BatchSwipe 的 sleep（秒）。
//   插入入口只有「某一步旁边的 ⏱」。
// ★ 2026-12-10：定义已搬进 static/data/action/generic.json（id='wait'）。
//   hasMs / defaultMs 这两个行为字段由 JSON 的 params 推导后填进来，见 jobLoadActions()。
let JOB_WAIT_ACTION = { id: 'wait', name: '等待', icon: '⏱', img: '', desc: '', hasMs: true, defaultMs: 1000 };

// 通用动作的段前缀
const JOB_GA_PREFIX = 'ga:';

// 按 id 取动作定义（含「等待」和「切换形态」——它们仍是合法链段，只是不在按钮组里）
function jobGenericActionById(id) {
    if (id === JOB_WAIT_ACTION.id) return JOB_WAIT_ACTION;
    return JOB_ALL_GENERIC_ACTIONS.filter(function (a) { return a.id === id; })[0] || null;
}

// 可在「通用动作按钮组」里直接插入的动作（不含等待）
function jobInsertableActions() {
    return JOB_GENERIC_ACTIONS;
}

// 判断某个 key 是不是通用动作段，是则返回动作定义
function jobGenericActionOfKey(key) {
    const k = String(key || '');
    if (k.indexOf(JOB_GA_PREFIX) !== 0) return null;
    return jobGenericActionById(k.slice(JOB_GA_PREFIX.length));
}

// ============================================================
// 图标渲染辅助：把 emoji 图标统一改成 .webp 图片
//
//   jobAppendIconImg(container, imgPath, opts)
//     container: 要挂图片的父元素（span / div）
//     imgPath:   图片路径（JOB_UI_IMG.* / ga.img），空则用 fallbackText
//     opts: { cls, size, alt, fallbackText }
//        - cls          图片的 class（如 'ga-ico-img' / 'seq-ico-img'）
//        - size         边长 px（默认 18）
//        - alt          alt 文案
//        - fallbackText 图片加载失败时兜底显示的 emoji / 文字
//
//   图片失败自动回退到 fallbackText，保证不出现破图。
// ============================================================
function jobAppendIconImg(container, imgPath, opts) {
    if (!container) return;
    opts = opts || {};
    const cls = opts.cls || 'job-ui-img';
    const size = opts.size || 18;
    const fallbackText = opts.fallbackText || '';
    const alt = opts.alt || '';

    // 没有图片（旧数据 / 未定义）→ 直接用兜底文字，保持原样
    if (!imgPath) {
        container.textContent = fallbackText;
        return;
    }

    const img = document.createElement('img');
    img.className = cls;
    img.src = imgPath;
    img.alt = alt;
    img.draggable = false;
    img.style.width = size + 'px';
    img.style.height = size + 'px';
    img.onerror = function () { container.textContent = fallbackText; };
    container.textContent = '';
    container.appendChild(img);
}

// 通用动作段没有棋盘落点，永远算「可见」
function jobIsGenericKey(key) {
    return !!jobGenericActionOfKey(key);
}

// ============================================================
// ★ 滑动时长 = **每一步**的参数（每步独立）
// ------------------------------------------------------------
//   · 滑动类步骤（植物槽 / 喂豆 / 铲子 / 拖拽神器）在**段上**带 `ms`；
//   · 编译时每段各用自己的 ms，互不影响；没有 ms 的段回落下面的固定缺省；
//   · 点击格子没有滑动，不带 ms。
//   ★ 作业集级「总水阀」（jobMeta.swipeMs）已**删除**（2026-12-06，用户判定它是
//     错误设计）：它允许被设成 0，再由「载入时固化到每个滑动段」抄成整份 0ms
//     种植（实库事故：一份作业集 443 段全 0ms = 瞬滑）。现在缺省只有一个来源
//     = 下面的常量；旧作业集文件里的 swipeMs 字段不再读、不再写（留在文件里无害）。
//   ★ 空值（''/null/非数字）一律当「没设置」-> 回落缺省，绝不当 0。
// ============================================================
const JOB_SWIPE_MS_DEFAULT = 80;

// ============================================================
// ★ 连击次数 / 切换形态次数的**唯一显示口径**（2026-12-11）
// ------------------------------------------------------------
//   上限 9999，与 agent 端 dsl.py 的 GENERIC_FORM_TIMES_MAX 一字不差。
//
//   ★ 为什么单独立一条：27b 的三处「连击次数」输入框初值原本写成
//       Math.min(20, Math.max(1, Number(st.times) || 1))
//     那个 20 是从「切换形态」JSON 的 params.def 抄来的**默认值**，
//     却被当成了上限 —— 凡是 >20 的连击（喂豆 ×65、点波 ×30…）
//     点进 ⚙ 一律显示成 20。更糟的是 bindInt 会把显示值当输入框的值，
//     用户随手改别的行触发 change 时，20 就被写回数据（显示错 → 数据错）。
//     块上的 ×N 与弹窗必须同一个口径，所以只留这一处换算。
const JOB_TIMES_MAX = 9999;

// 这一步的连击次数（显示用）：合法正数原样，缺省/非法回落 def，再夹到 1~9999。
function jobStepTimesValue(st, def) {
    const n = parseInt(st && st.times, 10);
    const base = (Number.isFinite(n) && n > 0) ? n : (def || 1);
    return Math.min(JOB_TIMES_MAX, Math.max(1, base));
}

// 段/步骤上的毫秒值 -> 数字（0 合法 = 瞬滑）；空值/非法/负数 -> null（= 没设置）。
//   ★ 不做上限夹取：**时长类参数没有上限**（2026-12-12 用户明确要求：
//     「所有要填的都没有上限，下限为 0」），下限由各消费方夹到 0。
//     这里绝不把 0 当缺省 —— `0 || 600` 那种写法是本文件反复出现的病根。
//   ★ 负数按「没设置」处理：客户端的输入框本来就 min=0/1，负数只可能来自手改 JSON，
//     让它回落缺省比原样显示 -3 更安全（26 处调用点都按 null = 没设置 处理）。
function jobMsValue(v) {
    if (v === undefined || v === null || v === '') return null;
    const n = Number(v);
    return (Number.isFinite(n) && n >= 0) ? n : null;
}

// ============================================================
// ★ 一步的「时长」（ms）的**唯一换算口**（2026-12-12）
// ------------------------------------------------------------
//   读已有数据时，只有 undefined / null / '' 才算「没设置」；**0 是合法值**。
//   以前 33-jobset-custom.js 写的是 `(st && st.ms) || 600` —— 0 被 `||` 吃成 600，
//   于是块上写「0ms」、⚙ 里显示 600，用户一点别的控件 600 就被写回数据（数据被改坏）。
//   那个字面量 600 是「自定义滑动」的**缺省值**，不是上限，所以只能当 def 用。
//   ★ 不做上限夹取（时长没有上限）；def 缺省给 0 = 「没设置时显示 0」。
function jobStepMsValue(v, def) {
    const n = jobMsValue(v);
    return (n === null) ? (def || 0) : n;
}

// 模型：GPT-6，思考强度：未知
const JOB_END_SETTLE_MS_DEFAULT = 60000;  // 收尾链执行后的结算超时

// 收尾面板的数字输入：清空 / 非数字 = 「恢复默认」，只有显式 0 才算 0。
//   ★ 病根（2026-12-11 第 8 条）：`Number('')` 等于 0 且 Number.isFinite(0) 为真，
//     所以「把框清空想恢复默认」被写成了 0 ——
//     endPostDelay 变 0 = 收尾前不再等待，endLoopCount 变 0 = 立刻收尾。
//     而「输入 abc」走 Number('abc')=NaN 反而正确回落默认，两种「没填」两套规矩。
function jobIntOrDef(v, def) {
    if (v === undefined || v === null) return def;
    const s = String(v).trim();
    if (!s) return def;                       // '' / 全空格 = 没填 = 恢复默认
    const n = Number(s);
    return Number.isFinite(n) ? n : def;
}

// ============================================================
// ★ 时长类输入框的上下限（2026-12-12）
// ------------------------------------------------------------
//   用户明确要求：「所有要填的都没有上限，下限为 0」——
//   所以**不再有 5000 / 10000 / 600000 这些「显示端上限」**：
//   凡是有上限的地方，块上显示与 ⚙ 弹窗就会各写一份，迟早对不上
//   （第 3 条：块上 6000ms、弹窗 5000；第 5/6 条：一打开弹窗就把越界值改掉）。
//   现在只在**写入端**（agent 的 compile.py / dsl.py）保留兜底夹取，前端照实显示。
//
//   ⚠️ 唯一保留的例外是**等待的下限 1ms**（不是上限）：agent 端 _dsl_seconds
//      （dsl.py）对非法 / <=0 / 缺失一律按 **1 秒**，所以「等待 0ms」存进去
//      实际会跑 1 秒 —— 让块上显示 0 就是在骗人。等待是有语义地不能填 0。
const JOB_WAIT_MS_DEFAULT = 1000;   // 等待段没设 ms 时的缺省（与 generic.json 的 def 一致）
const JOB_WAIT_MS_MIN = 1;          // 等待 < 1ms 在 agent 端会被当成 1 秒，不让填
// 捡豆：5 指同时滑动，一个时长管 5 条线。缺省 300ms（2026-12-12 用户指定；
//   以前后端写死 100ms，前端根本摸不到）。与 dsl.py 的 GENERIC_BEAN_MS 保持一致。
//   ⚠️ 后端 GENERIC_BEAN_MS **仍是 100** —— 它只管「老段没有 ms」的兜底，
//      用户明确要求「老的保持 100，新设的才用 300」，所以新插入的捡豆段会由
//      jobDefParamsPatch() 显式写上 ms=300，老段没有 ms 就还是 100。
const JOB_BEAN_MS_DEFAULT = 300;

// 插入通用动作时，把「有 def 的参数」显式写进段里。
//   ★ 为什么必须有这一步（2026-12-12）：参数声明里的 def 只在**界面显示**时当缺省，
//     不写进段的话，段上就没有这个字段 —— 运行时无法区分
//     「用户就想用默认值」和「这是老数据、当初还没有这个参数」。
//     捡豆就是活例子：老段没有 ms 要按 100 跑，新段必须显式带上 300。
//   只带**声明了 params 且有 def** 的动作（点波/加速没有参数，不受影响）。
function jobDefParamsPatch(ga) {
    const out = {};
    jobActionParams(ga).forEach(function (p) {
        if (p && p.key && p.def !== undefined && p.def !== null) out[p.key] = p.def;
    });
    return out;
}

// 「等待」这一步的毫秒数 —— 块上（27c）和 ⚙ 弹窗（27b）共用这一个口径。
//   ★ 为什么等不了 0：agent 端 _dsl_seconds（dsl.py）对非法 / <=0 / 缺失**一律按 1 秒**，
//     所以「等待 0ms」实际会跑 1 秒 —— 块上显示 0 就是在骗人（第 2 条）。
//     这里把 0 / 负数一并抬到下限 1，两边显示的都是「实际会跑多久」。
function jobWaitMsValue(v) {
    const n = jobMsValue(v);
    return (n === null) ? JOB_WAIT_MS_DEFAULT : Math.max(JOB_WAIT_MS_MIN, n);
}
// 这个段键要不要「滑动时长」？
//   植物槽（cardN / patch_slotN）、喂豆、铲子、拖拽类神器 -> 要（都是 swipe）
//   点击格子（dslType='tap'）-> 不要；通用动作段（ga:*）另有 ms 语义 -> 不要
//   ★ 植物槽用正则判定、不用 jobAllSlotKeys()：补种的 patch_slotN 不在那张表里，
//     但 compile.py 一样按植物槽把它编译成 swipe —— 漏了它，这一步的 ms 就写不进去。
function jobSegNeedsSwipeMs(key) {
    const k = String(key || '');
    if (!k || jobIsGenericKey(k)) return false;
    const act = (typeof jobBoardActionById === 'function') ? jobBoardActionById(k) : null;
    if (act) return act.dslType !== 'tap';
    return /^(?:card|patch_slot)\d+$/.test(k);
}

// 当前编辑的是不是 boss 棋盘（'late' tab = boss）
function jobIsBossBoard() {
    try {
        return (document.querySelector('.tab.active')?.dataset.tab === 'late');
    } catch (e) { return false; }
}

// ---- boss 关槽位：三态覆盖层 ---------------------------------------------
// bossSlots[i] 的 key 不存在 = 沿用普通关同槽（槽位栏半透明显示）；
//               = null      = 明确删除（boss 关不用这个槽，也不沿用）；
//               = '植物名'   = 覆盖成这个植物。
// （旧数据里的空串 '' 按「沿用」兼容处理。）

// 三态判定：'inherit' | 'blocked' | 'override'
function jobBossSlotState(t, i) {
    const b = (t && t.bossSlots) || {};
    if (!Object.prototype.hasOwnProperty.call(b, i)) return 'inherit';
    const v = b[i];
    if (v === null) return 'blocked';
    if (v) return 'override';
    return 'inherit';   // '' 旧数据 = 沿用
}

// 指定语境（bossCtx=true=boss 关）下槽位 i 的有效植物名
function jobSlotNameCtx(t, i, bossCtx) {
    if (!t) return '';
    if (bossCtx) {
        const st = jobBossSlotState(t, i);
        if (st === 'blocked') return '';          // 已删除：boss 关没有这个槽
        if (st === 'override') return t.bossSlots[i];
    }
    return t.slots[i] || '';
}

// 当前编辑 tab 语境版（槽位栏/选择器用）
function jobSlotNameCur(t, i) {
    return jobSlotNameCtx(t, i, jobIsBossBoard());
}

// boss 语境下该槽是否是「沿用」（未覆盖也未删除）
function jobSlotInherited(t, i) {
    return jobBossSlotState(t, i) === 'inherit';
}

// 某语境下的完整有效槽位表 {1:'豌豆',...}（boss = 覆盖层三态求值）
function jobEffSlots(t, bossCtx) {
    const out = {};
    for (let i = 1; i <= 8; i++) out[i] = jobSlotNameCtx(t, i, bossCtx);
    return out;
}

// ★ boss 槽位与普通关是否一致 —— 驱动「boss 关」下拉栏的显示形态：
//   有任何「删除」或「值不同的覆盖」都算不一致；覆盖成同名植物视为一致。
function jobBossSlotsDiffer(t) {
    for (let i = 1; i <= 8; i++) {
        const st = jobBossSlotState(t, i);
        if (st === 'blocked') return true;
        if (st === 'override' && t.bossSlots[i] !== (t.slots[i] || '')) return true;
    }
    return false;
}

// 取某条链在指定 board 上对应的字段名
//
// ★ forceBoss：显式指定「这次按 boss 处理」，优先于引用判断。
//   为什么需要它：导出时 jobBuild 会把 t.boardLate 作为参数传进来建 boss 链，
//   而调用 jobGetChainOrder 的入口不只导出一条路径 ——
//   如果那块棋盘恰好不是当前正在编辑的全局 boardLate，靠 === 判断会误判成普通关，
//   结果 boss 链读了 t.loopOrder（把普通关的通用动作串进 boss 关）。
function jobChainField(which, board, forceBoss) {
    const isBoss = (forceBoss === true)
        || (board === boardLate)
        || (board === undefined && jobIsBossBoard());
    return isBoss ? JOB_FIELD_MAP[which].boss : JOB_FIELD_MAP[which].normal;
}

// 「动作后等待」的字段名（跟当前编辑的 tab 走）
function jobWaitField() {
    return jobIsBossBoard() ? JOB_FIELD_MAP.wait.boss : JOB_FIELD_MAP.wait.normal;
}

// 「槽位形态」的字段名（跟当前编辑的 tab 走）
function jobModesField() {
    return jobIsBossBoard() ? JOB_FIELD_MAP.modes.boss : JOB_FIELD_MAP.modes.normal;
}

// 该槽在这一段里包含哪些落点。每项带 gidx = 它在「本槽全部落点」里的真实下标。
// picked 存在时用它（融合/拆出的块可能是若干不连续的株），否则用 [from, to) 区间。
//
// ★ 段内顺序（seg.order）：
//   默认按棋盘上的 seq（= 格子1_1 → 1_2 → 1_3 …）。
//   作者可以在链条里拖动 chip 打乱块内顺序，此时 seg.order 记录「落点下标」的
//   自定义先后（如 [2,0,1]）。order 的长度与 picked/区间展开的落点一致；
//   对不上的部分（增删落点后）按 seq 追加到末尾，保证不丢落点。
function jobSegPlacements(board, seg, which) {
    // ★ 通用动作段没有落点，直接返回空
    if (!seg || jobIsGenericKey(seg.key)) return [];
    const all = jobPlacementsOf(board, seg.key, which);
    const total = all.length;
    let idxs;
    if (Array.isArray(seg.picked) && seg.picked.length) {
        idxs = seg.picked.slice();
    } else if (seg.from === 0 && (seg.to === null || seg.to === undefined)) {
        idxs = all.map(function (_, i) { return i; });
    } else {
        const to = (seg.to === null || seg.to === undefined) ? total : seg.to;
        idxs = [];
        for (let g = (seg.from | 0); g < to; g++) idxs.push(g);
    }

    // ★ P0 第二步（2026-11-02）：段里带 `sids` 时，**按稳定身份找落点**，不再按位置下标。
    //   为什么：`picked/from-to` 是「该槽在该链里的第 N 个落点」，同格放两株时
    //   「删掉第 2 株」会让 picked 里的 1 越界被丢掉 —— 表现为**这一株从链里消失**；
    //   或者删第 1 株时下标前移、步骤「换了人」。
    //   ★ 老作业集没有 `sids` -> 走下面的老逻辑，行为一字不改（这就是「旧作业集也能跑」）。
    if (Array.isArray(seg.sids) && seg.sids.length === idxs.length) {
        const mapped = [];
        for (let i = 0; i < seg.sids.length; i++) {
            const want = seg.sids[i];
            if (!want) { mapped.push(idxs[i]); continue; }      // 没写 sid 的那一项按老口径
            let hit = -1;
            for (let k = 0; k < all.length; k++) {
                let sid = '';
                try {
                    sid = jobPlacementKey(which, seg.key, all[k].r, all[k].c, all[k].item.seq);
                } catch (e) { sid = ''; }
                if (sid === want) { hit = k; break; }
            }
            // 找不到 = 这一株已经不在了 -> 丢掉（等价于老的「严格读棋盘」）
            if (hit !== -1) mapped.push(hit);
        }
        // 去重（同一个 sid 只留一次），保持原顺序
        const seen2 = {};
        idxs = mapped.filter(function (g) {
            if (seen2[g]) return false;
            seen2[g] = true;
            return true;
        });
    }

    // ★ 严格读取棋盘：丢掉棋盘上不存在的下标（植物被删掉后，
    //   picked/from-to 里会留下越界值；不清理的话段会「看起来还在」，
    //   但实际渲染为空，拖动时又拿不到落点 → 幽灵段）。
    const seen = {};
    idxs = idxs.filter(function (g) {
        g = Number(g);
        if (!Number.isFinite(g) || g < 0 || g >= total) return false;
        if (seen[g]) return false;
        seen[g] = true;
        return true;
    });

    // ★ 应用自定义块内顺序
    if (Array.isArray(seg.order) && seg.order.length) {
        const want = seg.order.map(Number).filter(function (g) {
            return idxs.indexOf(g) !== -1;
        });
        const rest = idxs.filter(function (g) { return want.indexOf(g) === -1; });
        idxs = want.concat(rest);      // 自定义在前，新增的落点按 seq 追加
    }

    return idxs.map(function (g) {
        const e = all[g];
        if (!e) return null;
        // 把真实下标挂在返回项上：调用方不必再靠 seg.from + i 去猜（融合后下标不连续）
        return { r: e.r, c: e.c, item: e.item, gidx: g };
    }).filter(Boolean);
}

// 某槽在链里分成了几段（用于判断是否已被拆开）
function jobSegCountFor(t, which, key) {
    return jobGetChainOrder(t, which).filter(function (s) { return s.key === key; }).length;
}

// 兼容旧调用
function jobGetSlotOrder(t) { return jobGetChainOrder(t, 'once'); }

// 某槽在指定形态下的落点（按 seq 排序）—— 单次与循环各自独立
function jobPlacementsOf(board, scopeId, selMode) {
    const out = [];
    if (!board) return out;
    for (let r = 0; r < board.length; r++) {
        for (let c = 0; c < board[r].length; c++) {
            (board[r][c] || []).forEach(function (it) {
                if (it.id !== scopeId) return;
                if (jobItemMode(it) !== selMode) return;
                out.push({ r: r, c: c, item: it });
            });
        }
    }
    out.sort(function (a, b) {
        const qa = (typeof a.item.seq === 'number') ? a.item.seq : 9999;
        const qb = (typeof b.item.seq === 'number') ? b.item.seq : 9999;
        if (qa !== qb) return qa - qb;
        // seq 相同/缺失时用全局落子序号兜底，保证顺序稳定
        const oa = (typeof a.item.ord === 'number') ? a.item.ord : 999999;
        const ob = (typeof b.item.ord === 'number') ? b.item.ord : 999999;
        return oa - ob;
    });
    return out;
}

// 某落点的稳定键（用于挂「动作后等待」）
function jobPlacementKey(mode, scopeId, r, c, seq) {
    return mode + '|' + scopeId + '|' + r + ',' + c + '|' + (seq || 0);
}

// 计算某条链的「全局种植序号」：按链条里段的先后、段内落点的先后，
// 给每个落点一个从 1 开始的**连续**序号（跨槽 / 跨块永不重号）。
// 这样顺序链里的编号是一整段 1..N，而不是每个块各自 1..N，
// 同时棋盘格子上同形态的角标也用它，保证链与棋盘一一对应。
// 返回 Map：键 = jobPlacementKey(which, key, r, c, seq) → 全局序号（1 起）。
function jobBuildGlobalSeq(board, t, which) {
    const map = new Map();
    if (!board || !t) return map;
    const seen = {};
    let idx = 0;
    const segs = jobGetChainOrder(t, which, board);
    segs.forEach(function (seg) {
        jobSegPlacements(board, seg, which).forEach(function (p) {
            if (!p || !p.item) return;
            const k = jobPlacementKey(which, seg.key, p.r, p.c, p.item.seq);
            if (seen[k]) return;      // 数据异常导致段重叠时，去重避免重号
            seen[k] = true;
            idx++;
            map.set(k, idx);
        });
    });
    return map;
}

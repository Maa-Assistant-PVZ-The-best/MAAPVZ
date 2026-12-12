// ============================================================
// 静态登记检查（repro_registry.js）—— 不开浏览器，只扫源码
//
// ★ 这个文件解决的是「**必须手工同步的几张表**」：
//   项目里有几处约定，漏一处就**静默失效**（不报错、界面看起来正常）：
//
//   ① 新弹窗必须登记两处：
//      · `base.css` 里写样式（本仓弹窗样式**按 id 逐条写**，没有公共类）
//        —— 漏了就是「点了没反应」（`#batchReplaceModal` 漏过一次）；
//      · `27` 的 `JOB_MODAL_SELECTORS`（键盘闸口）—— 漏了弹窗里按 W/S/Ctrl+Z
//        会漏到主界面。
//   ② 手机壳（`44`）的 `screenGroups()` 必须登记每个「屏块」——
//      漏了那个块在手机上**永远看不见**，或者切屏时一直挂在屏幕上。
//   ③ `dataset` 契约：`27` 写 `chip.dataset.slot / act`、`sec.dataset.which`，
//      `44` 读它们 —— 一边改名另一边就**静默不工作**（桌面还完全看不出来）。
//   ④ `44` 会**包一层**既有全局函数（setStatus / jobLoadTable / …）。
//      被包的那个函数一旦改名，包了个 null，手机端功能静默消失。
//   ⑤ 棋盘同格缩略图：`JOB_CELL_MAX_MARKS`（08）必须等于 CSS 里 `.job-pN` 的最大 N
//      —— 改一个不改另一个，角标数和实际能摆的位置就对不上。
//
// 运行：node tests\repro_registry.js
// 退出码：0 = 全过；1 = 有断言失败
// ============================================================
'use strict';
const fs = require('fs');
const path = require('path');

const ROOT = path.join(__dirname, '..');
const JS_DIR = path.join(ROOT, 'static', 'js');
const readF = function (p) { return fs.readFileSync(p, 'utf8'); };

const html = readF(path.join(ROOT, 'static', 'index.html'));
const css = readF(path.join(ROOT, 'static', 'css', 'base.css'));

// ★ 2026-12-05：「有机」前端样式层（HANDOFF §10.25）。
//   它**只在有机模式下由 17-frontend-mode.js 注入**，绝不进 index.html 的 <link>，
//   也绝不并进 base.css —— 经典模式必须一个字节都不加载。
const ORGANIC_CSS_FILE = path.join(ROOT, 'static', 'css', 'organic.css');
let organicCss = '';
try { organicCss = readF(ORGANIC_CSS_FILE); } catch (e) { organicCss = ''; }

const jsFiles = fs.readdirSync(JS_DIR).filter(function (f) { return f.endsWith('.js'); });
const js = {};
jsFiles.forEach(function (f) { js[f] = readF(path.join(JS_DIR, f)); });
const J = function (f) { return js[f] || ''; };
// 拆分后同一个契约可能落在任意一个 27x 文件里 —— 一律按「全仓拼接」来查
const ALL_JS = jsFiles.map(function (f) { return js[f]; }).join('\n');
// 手机壳的源码（第 1 节就要用，所以提到最前面声明）
const M44 = J('44-jobset-mobile.js');

let fails = 0;
function ok(cond, msg) {
    if (cond) { console.log('  ✅ ' + msg); return; }
    fails++;
    console.log('  ❌ ' + msg);
}
function eq(a, b, msg) {
    ok(JSON.stringify(a) === JSON.stringify(b), msg + '（实际=' + JSON.stringify(a) + '，期望=' + JSON.stringify(b) + '）');
}
function section(t) { console.log('\n' + t); }

// ============================================================
// 1）弹窗三处登记
// ============================================================
section('1. 弹窗：index.html ⟷ base.css ⟷ JOB_MODAL_SELECTORS');

// 面板型弹窗 = `<div id="X">` 紧跟 `<div class="Y-panel">`
// （`#plantPicker` / `#outerPicker` 是行内样式 + display 控制，不走这套）
const panels = [];
const panelRe = /<div id="([A-Za-z]+)">\s*<div class="[a-z]+-panel"/g;
let m;
while ((m = panelRe.exec(html))) panels.push(m[1]);
for (const match of html.matchAll(/<dialog id="([A-Za-z]+)"/g)) panels.push(match[1]);
ok(panels.length >= 15, '扫到面板型弹窗 ' + panels.length + ' 个');

const selBlock = (ALL_JS.match(/const JOB_MODAL_SELECTORS = \[([\s\S]*?)\];/) || [])[1] || '';
const selIds = [];
const selRe = /'#([A-Za-z]+)(?:\.|\[open\])/g;
while ((m = selRe.exec(selBlock))) selIds.push(m[1]);
ok(selIds.length >= 15, 'JOB_MODAL_SELECTORS 扫到 ' + selIds.length + ' 条');

panels.forEach(function (id) {
    ok(selIds.indexOf(id) !== -1,
        '弹窗 #' + id + ' 已登记 JOB_MODAL_SELECTORS（否则键盘会漏到主界面）');
});
panels.forEach(function (id) {
    ok(css.indexOf('#' + id) !== -1,
        '弹窗 #' + id + ' 在 base.css 里有样式（漏了就是「点了没反应」）');
});
selIds.forEach(function (id) {
    const inHtml = html.indexOf('id="' + id + '"') !== -1;
    // 手机壳里用 createElement 动态建的弹窗（#mSlotSheet / #mHelpSheet …）——
    // 只要 `44` 里出现这个 id 字面量就算「真实存在」，不必进 index.html。
    // 手机壳里用 createElement 动态建的弹窗（#mSlotSheet / #mHelpSheet …）、
    // 有机层 49 建出来的舞台（#orbStage）—— 只要**全仓任意 JS**里出现这个 id
    // 字面量就算「真实存在」，不必进 index.html。
    const byJs = ALL_JS.indexOf("'" + id + "'") !== -1 || ALL_JS.indexOf('"' + id + '"') !== -1;
    ok(inHtml || byJs, '登记项 #' + id + ' 在页面里真实存在（index.html 或 JS 动态创建）');
});

// ============================================================
// 2）手机壳：screenGroups 必须登记每个屏块
// ============================================================
section('2. 手机壳：screenGroups() 必须登记所有屏块');

ok(!!M44, '44-jobset-mobile.js 存在（手机壳）');
['colBoard', 'colSlots', 'jobsetPanel'].forEach(function (id) {
    ok(M44.indexOf("'" + id + "'") !== -1 || M44.indexOf(id) !== -1,
        '屏块 #' + id + ' 已在 screenGroups() 里登记');
});
// 反查：index.html 里每个 id="colXxx" 的列都必须被登记
const cols = [];
const colRe = /id="(col[A-Za-z]+)"/g;
while ((m = colRe.exec(html))) cols.push(m[1]);
ok(cols.length >= 2, 'index.html 扫到列容器 ' + cols.length + ' 个：' + cols.join(', '));
cols.forEach(function (id) {
    ok(M44.indexOf(id) !== -1, '列 #' + id + ' 已在 screenGroups() 里登记（漏了手机上永远看不到）');
});
// 底部导航与屏名一一对应
const tabsInJs = (M44.match(/const TABS = \[([^\]]*)\]/) || [])[1] || '';
const tabNames = tabsInJs.split(',').map(function (s) { return s.trim().replace(/^'|'$/g, ''); }).filter(Boolean);
ok(tabNames.length >= 3, '44 里声明了 ' + tabNames.length + ' 个屏：' + tabNames.join(','));
tabNames.forEach(function (t) {
    ok(html.indexOf('data-mtab="' + t + '"') !== -1,
        '底部导航里有 data-mtab="' + t + '" 的按钮（否则那个屏永远进不去）');
});

// ============================================================
// 3）dataset 契约（27 写 ⟷ 44 读）
// ============================================================
section('3. dataset 契约：27 写 ⟷ 44 读（缺一边就静默不工作）');

const pairs = [
    { key: 'slot', why: '槽位长按 / 连点切链条' },
    { key: 'act', why: '✎ / ✕ 不被长按接管' },
    { key: 'which', why: '拖拽判断落在哪条链' },
];
pairs.forEach(function (p) {
    ok(ALL_JS.indexOf('dataset.' + p.key) !== -1,
        '写方（27x 任一文件）写了 dataset.' + p.key + '（' + p.why + ' 的数据来源）');
    ok(M44.indexOf('dataset.' + p.key) !== -1,
        '44 读了 dataset.' + p.key + '（' + p.why + '）');
});

// ============================================================
// 4）44 包装的全局函数必须真有定义
// ============================================================
section('4. 44 包了一层的全局函数都必须有定义（改名 = 静默失效）');

const wrapped = [];
const arrRe = /\[((?:\s*'[A-Za-z_]\w*'\s*,?)+)\]\.forEach\(function\s*\(\s*fn\s*\)/g;
while ((m = arrRe.exec(M44))) {
    m[1].split(',').map(function (s) { return s.trim().replace(/^'|'$/g, ''); })
        .filter(Boolean)
        .forEach(function (n) { if (wrapped.indexOf(n) === -1) wrapped.push(n); });
}
const winRe = /window\.([A-Za-z_]\w*)\s*=\s*function/g;
while ((m = winRe.exec(M44))) {
    if (wrapped.indexOf(m[1]) === -1) wrapped.push(m[1]);
}
ok(wrapped.length >= 4, '扫到被包装函数 ' + wrapped.length + ' 个：' + wrapped.join(', '));

wrapped.forEach(function (n) {
    const re = new RegExp('function\\s+' + n + '\\s*\\(|\\b' + n + '\\s*=\\s*function'
        + '|(?:var|let|const)\\s+' + n + '\\b');
    const found = jsFiles.filter(function (f) {
        return f !== '44-jobset-mobile.js' && re.test(js[f]);
    });
    ok(found.length > 0,
        n + ' 在 ' + (found.join(', ') || '（无！改名了？）') + ' 里有定义');
});

// ============================================================
// 5）棋盘同格缩略图：JOB_CELL_MAX_MARKS ⟷ CSS .job-pN
// ============================================================
section('5. JOB_CELL_MAX_MARKS ⟷ CSS 的 .job-pN 条数');

const maxMarks = Number((J('08-board-data.js').match(/JOB_CELL_MAX_MARKS\s*=\s*(\d+)/) || [])[1]);
ok(!!maxMarks, '08 里扫到 JOB_CELL_MAX_MARKS = ' + maxMarks);

const pNums = [];
const pRe = /\.job-p(\d+)\b/g;
while ((m = pRe.exec(css))) {
    const n = Number(m[1]);
    if (pNums.indexOf(n) === -1) pNums.push(n);
}
const maxP = pNums.length ? Math.max.apply(null, pNums) : 0;
eq(maxMarks, maxP, 'JOB_CELL_MAX_MARKS 必须等于 CSS 里最大的 .job-pN（否则「+N」角标数和实际摆位对不上）');

// ============================================================
// 6）唯一入口：关键函数全仓只能有一处定义
//    ★ 这一节就是「防止以后另起一套」的门禁 —— 谁要是复制粘贴出一个
//      jobApplyDrop2 / 自己写个新的段写回函数，这里当场红。
//      真需要新入口时：**改这个已有函数**，不要在旁边再长一个。
// ============================================================
section('6. 唯一入口：关键函数全仓只能有一处定义');

const UNIQUE = [
    ['jobStoreSteps', '链条段写回（唯一写盘口）'],
    ['jobApplyDrop', '同链排序（唯一 drop 出口）'],
    ['jobMoveStepsToChain', '跨链搬运（唯一出口）'],
    ['jobCellQueueMove', '格内方块排序（唯一出口）'],
    ['jobCommitSupplyOrder', '补给顺序写回（唯一出口）'],
    ['jobSaveLocal', '撤销记录点 + 本地缓存（唯一通道）'],
    ['jobResolveSteps', '链 → 步骤解析（唯一真相来源）'],
    ['jobSegsToSteps', '段 → 步骤'],
    ['jobStepsToSegs', '步骤 → 段'],
    ['jobPinSteps', '变动后按 sid 重定位落点（身份靠 sid，gidx 只写兼容字段）'],
    ['jobBuild', '导出 JSON（唯一真源）'],
    ['setStatus', '状态提示（唯一通道）'],
];
UNIQUE.forEach(function (pr) {
    const re = new RegExp('function\\s+' + pr[0] + '\\s*\\(');
    const hits = jsFiles.filter(function (f) { return re.test(js[f]); });
    ok(hits.length === 1,
        pr[0] + '（' + pr[1] + '）全仓恰好 1 处：' + (hits.join(', ') || '（无！）'));
});

// ============================================================
// 7）预算式门禁：行内样式 / !important / 原生弹窗「只能降不能升」
//    ★ 写手机断点、加覆盖样式时，最省事的做法就是再来一条 !important 或
//      往 HTML 塞行内 style —— 那正是让样式越来越脆的原因。
//      这里给硬上限：**新增代码不许把数字推高**（要加就先把旧的清掉）。
// ============================================================
section('7. 预算门禁：行内样式 / !important / 原生弹窗只能变少');

const inlineCnt = (html.match(/style="/g) || []).length;
const impCnt = (css.match(/!important/g) || []).length;
const organicImpCnt = (organicCss.match(/!important/g) || []).length;
const mobileSheets = ['mobile', 'mobile-actions', 'mobile-pickers', 'mobile-motion'];
const mobileCss = mobileSheets.map(function (file) {
    const sheet = readF(path.join(ROOT, 'static', 'css', file + '.css'));
    ok(html.includes('/static/css/' + file + '.css') && sheet.includes('body.m-app'),
        file + '.css 由入口加载并限定手机模式');
    return sheet;
}).join('\n');
const nativeCnt = (function () {
    let n = 0;
    jsFiles.forEach(function (f) {
        n += (js[f].match(/(window\.)?(alert|confirm|prompt)\(/g) || []).length;
    });
    return n;
})();

const BUDGET = [
    ['index.html 行内 style', inlineCnt, 53,
        '新增样式请写进 base.css；行内样式会让后面的覆盖只能靠 !important'],
    ['base.css 里 !important', impCnt, 46,
        '!important 变多 = 又有行内样式在挡路，先把它搬进 CSS'],
    // ★ 2026-12-05：organic.css 是整段搬来的"覆盖式皮肤"，!important 天生多。
    //   它单独一条预算（**冻结在落地时的数字，只能降不能升**），
    //   不能因为它是新文件就放开 —— 那是把「预算只能降」这条规矩绕过去。
    ['organic.css 里 !important', organicImpCnt, 121,
        '有机层预算已冻结：改规则可以，不许再往里加 !important'],
    ['手机样式 !important', (mobileCss.match(/!important/g) || []).length, 0,
        '使用手机状态选择器，先整理阻挡适配的行内样式'],
    ['原生 alert/confirm/prompt', nativeCnt, 16,
        '新代码请用 setStatus / 项目自己的面板，不要弹系统窗'],
];
BUDGET.forEach(function (b) {
    ok(b[1] <= b[2],
        b[0] + ' = ' + b[1] + '（上限 ' + b[2] + '，只能降不能升）' + (b[1] > b[2] ? ' —— ' + b[3] : ''));
});

// ============================================================
// 8）落子动作注册表 ↔ 图标表 / 编号唯一性
//    新加落子动作最容易漏两处：图标没配（悄悄回退成铲子占位）、
//    armedNo 撞号（按 W/S 选到的不是你以为的那个动作）。
// ============================================================
section('8. 落子动作：imgKey 必须有图、armedNo 唯一且 ≥9');

const ACT_SRC = J('15-board-actions.js');
// 去掉整行注释，免得把文件头注释里的示例条目也扫进来
const ACT_NC = ACT_SRC.split('\n')
    .filter(function (l) { return l.trim().indexOf('//') !== 0; })
    .join('\n');
const FIELD_SRC = J('24-jobset-fields.js');

const imgKeys = [];
let m8;
const ikRe = /imgKey:\s*'([A-Za-z0-9_]+)'/g;
while ((m8 = ikRe.exec(ACT_NC))) imgKeys.push(m8[1]);
ok(imgKeys.length >= 3, '扫到落子动作 imgKey ' + imgKeys.length + ' 个：' + imgKeys.join(', '));
imgKeys.forEach(function (k) {
    ok(new RegExp('\\b' + k + '\\s*:').test(FIELD_SRC),
        'imgKey「' + k + '」在 24-jobset-fields.js 的 JOB_UI_IMG 里有对应图');
});

const armNos = [];
const anRe = /armedNo:\s*(\d+)/g;
while ((m8 = anRe.exec(ACT_NC))) armNos.push(Number(m8[1]));
ok(armNos.length >= 3, '扫到 armedNo ' + armNos.length + ' 个：' + armNos.join(', '));
const dupA = armNos.filter(function (v, i) { return armNos.indexOf(v) !== i; });
ok(dupA.length === 0, 'armedNo 不重复（重复的：' + (dupA.join(', ') || '无') + '）');
armNos.forEach(function (n) {
    ok(n >= 9, 'armedNo ' + n + ' ≥ 9（1-8 是植物槽，被占用会选错动作）');
});

// ------------------------------------------------------------
// 8b）★ 2026-12-10：动作清单外置到 static/data/action/*.json
//     JSON 里的动作在页面加载后会被 push 进注册表 —— 上面那套「扫 JS 源码」的
//     断言**扫不到它们**，所以这里单独校验一遍。漏了的后果都是「静默错」：
//       · dslType 不是 agent 认的 -> 运行时跳过，等于没执行
//       · armedNo 与 JS 里或彼此撞号 -> W/S 选到别的动作
//       · imgKey 在 JOB_UI_IMG 里没有 -> 悄悄回退成铲子占位
// ------------------------------------------------------------
section('8b. 动作清单 JSON：dslType 合法 / armedNo 不撞号 / imgKey 有图');

const ACTION_DIR = path.join(ROOT, 'static', 'data', 'action');
function readActionJson(name) {
    try {
        return JSON.parse(fs.readFileSync(path.join(ACTION_DIR, name), 'utf8'));
    } catch (e) {
        ok(false, '读取 static/data/action/' + name + ' 失败：' + e.message);
        return null;
    }
}

// agent 认的落子动作 dslType（必须与 agent/jobset/compile.py 的起点分支同步）
const DSL_TYPES_OK = ['plant', 'feed', 'shovel', 'tap', 'artifactswipe'];

const boardJson = readActionJson('board.json');
// 坐标表（agent 侧）—— 校验 from 是否真实存在（§8c 也用它，这里先读一次）
let coordsJson = {};
try {
    coordsJson = JSON.parse(fs.readFileSync(
        path.join(ROOT, '..', '..', 'agent', 'assets', 'resource', 'coords.json'), 'utf8'));
} catch (e) {
    ok(false, '读取 agent/assets/resource/coords.json 失败：' + e.message);
}
if (boardJson) {
    ok(Array.isArray(boardJson.actions), 'board.json 有 actions 数组');
    const jActs = Array.isArray(boardJson.actions) ? boardJson.actions : [];
    const jIds = [];
    jActs.forEach(function (a) {
        const id = String((a && a.id) || '');
        ok(!!id, 'board.json 每条都有 id（' + (id || '??') + '）');
        if (!id) return;
        ok(jIds.indexOf(id) === -1, 'board.json 内 id 不重复：' + id);
        jIds.push(id);

        ok(DSL_TYPES_OK.indexOf(String(a.dslType || '')) !== -1,
            'board.json「' + id + '」的 dslType「' + a.dslType + '」是 agent 认的类型');

        const no = Number(a.armedNo);
        ok(Number.isFinite(no) && no >= 9,
            'board.json「' + id + '」armedNo=' + a.armedNo + ' 是 ≥9 的整数');
        ok(armNos.indexOf(no) === -1,
            'board.json「' + id + '」armedNo=' + no + ' 没有和 JS 里的动作撞号');

        if (a.imgKey) {
            ok(new RegExp('\\b' + a.imgKey + '\\s*:').test(FIELD_SRC),
                'board.json「' + id + '」的 imgKey「' + a.imgKey + '」在 JOB_UI_IMG 里有图');
        }

        // ★ 2026-12-10 晚：dsl / dslTemplate 校验 —— 写错就是「运行时动作消失」的静默错
        //   落子动作的占位符只有 {src}/{dst}/{ms} 三个（落点来自棋盘，不是动作参数）。
        ['dsl', 'dslTemplate'].forEach(function (fk) {
            const v = a[fk];
            if (v === undefined || v === null) return;
            ok(typeof v === 'string' && v.trim().length > 0,
                'board.json「' + id + '」的 ' + fk + ' 是非空字符串');
            const ph = String(v).match(/\{[^}]*\}/g) || [];
            ph.forEach(function (p) {
                ok(['{src}', '{dst}', '{ms}'].indexOf(p) !== -1,
                    'board.json「' + id + '」的占位符 ' + p + ' 合法（只认 {src}/{dst}/{ms}）');
            });
        });
        // 不许再用上一版自创模板语法（{@坐标} / {#i} / repeat: / combo:）
        ['dsl', 'dslTemplate'].forEach(function (fk) {
            const v = a[fk];
            if (typeof v !== 'string') return;
            ['{@', '{#i}', 'repeat:', 'combo:'].forEach(function (mark) {
                ok(v.indexOf(mark) === -1,
                    'board.json「' + id + '」的 ' + fk + ' 不含旧语法「' + mark + '」');
            });
        });
        // from 必须是坐标表里真实存在的键（否则 {src} 算不出来）
        if (a.from) {
            const okFrom = (a.from in coordsJson)
                || (('种植物_初始化_' + a.from) in coordsJson)
                || (('神器_初始化_' + a.from) in coordsJson);
            ok(okFrom, 'board.json「' + id + '」的 from「' + a.from + '」在 coords.json 里');
        }
    });
    // 与 JS 注册表合起来看，全局仍不许撞号
    const allNos = armNos.concat(jActs.map(function (a) { return Number(a.armedNo); }));
    const dup2 = allNos.filter(function (v, i) { return allNos.indexOf(v) !== i; });
    ok(dup2.length === 0, 'JS + JSON 合并后 armedNo 全局不重复（重复：' + (dup2.join(', ') || '无') + '）');
}

const genericJson = readActionJson('generic.json');
if (genericJson) {
    ok(Array.isArray(genericJson.actions), 'generic.json 有 actions 数组');
    const gActs = Array.isArray(genericJson.actions) ? genericJson.actions : [];
    const gIds = [];
    gActs.forEach(function (a) {
        const id = String((a && a.id) || '');
        ok(!!id, 'generic.json 每条都有 id（' + (id || '??') + '）');
        if (!id) return;
        ok(gIds.indexOf(id) === -1, 'generic.json 内 id 不重复：' + id);
        gIds.push(id);
        // 参数声明若写了必须是 int 型（当前参数系统只支持 int）
        (Array.isArray(a.params) ? a.params : []).forEach(function (p) {
            ok(p && p.key, 'generic.json「' + id + '」的参数项有 key');
            ok(!p || !p.type || p.type === 'int',
                'generic.json「' + id + '」参数「' + (p && p.key) + '」是 int 型（当前只支持 int）');
        });

        // ★ 2026-12-10 晚：dsl / dslTemplate 校验（写错 = 运行时动作消失的静默错）
        //   允许三种写法：
        //     dsl          完整串（无占位符，可原样粘去调试）
        //     dslTemplate  字符串模板（{名字} = params 里的 key）
        //     dslTemplate  查找表（{值: 模板}，靠 dslPick 指定拿哪个字段的值当键）
        const tplList = [];
        if (typeof a.dsl === 'string') tplList.push(a.dsl);
        if (typeof a.dslTemplate === 'string') {
            tplList.push(a.dslTemplate);
        } else if (a.dslTemplate && typeof a.dslTemplate === 'object'
                   && !Array.isArray(a.dslTemplate)) {
            ok(typeof a.dslPick === 'string' && a.dslPick.trim().length > 0,
                'generic.json「' + id + '」的 dslTemplate 是查找表 -> 必须写 dslPick（拿哪个字段的值当键）');
            Object.keys(a.dslTemplate).forEach(function (bk) {
                const bv = a.dslTemplate[bk];
                ok(typeof bv === 'string' && bv.trim().length > 0,
                    'generic.json「' + id + '」查找表项「' + bk + '」是非空字符串');
                if (typeof bv === 'string') tplList.push(bv);
            });
        } else if (a.dslTemplate !== undefined && a.dslTemplate !== null) {
            ok(false, 'generic.json「' + id + '」的 dslTemplate 只能是字符串或查找表'
                + '（不再支持分支数组 [{when, dsl}]）');
        }
        // ★ 完整串（dsl）里**不许**有任何占位符 —— 它的意义就是「能原样粘去跑」
        if (typeof a.dsl === 'string') {
            const phd = a.dsl.match(/\{[^{}]*\}/g) || [];
            ok(phd.length === 0,
                'generic.json「' + id + '」的 dsl 是完整串，不含占位符（实际：'
                + (phd.join(' ') || '无') + '）—— 带参数的请改用 dslTemplate');
        }
        // ★ repeatParam 必须指向一个真实声明过的参数
        if (a.repeatParam !== undefined && a.repeatParam !== null) {
            const rp = String(a.repeatParam);
            const declaredRp = (Array.isArray(a.params) ? a.params : [])
                .some(function (p) { return p && p.key === rp; });
            ok(declaredRp,
                'generic.json「' + id + '」的 repeatParam「' + rp + '」在 params 里有声明');
        }
        tplList.forEach(function (t) {
            // 模板里允许的占位符：{参数名} / {ms秒}
            //   ⚠️ 走专属弹窗的动作（customPicker，如 custom）字段由弹窗直接写进段，
            //      不经过 params 声明 —— 那几个字段单独放行。
            const PICKER_FIELDS = ['from', 'to', 'ms', 'pairs', 'times', 'act'];
            const isPicker = a.customPicker === true;
            const phs = t.match(/\{[^{}]*\}/g) || [];
            phs.forEach(function (ph) {
                const inner = ph.slice(1, -1);
                if (inner === 'ms秒') return;
                if (isPicker && PICKER_FIELDS.indexOf(inner) !== -1) return;
                // 其余必须能在 params 里找到同名声明
                const declared = (Array.isArray(a.params) ? a.params : [])
                    .some(function (p) { return p && p.key === inner; });
                ok(declared,
                    'generic.json「' + id + '」模板里的 {' + inner + '} 在 params 里有声明');
            });
            // ★ 不许再用上一版自创模板语法（{@坐标} / {#i} / repeat: / combo:）
            ['{@', '{#i}', 'repeat:', 'combo:'].forEach(function (mark) {
                ok(t.indexOf(mark) === -1,
                    'generic.json「' + id + '」的模板不含旧语法「' + mark + '」');
            });
        });
    });
}

// ------------------------------------------------------------
// 8c）★ 2026-12-10：神器清单外置到 static/data/artifact.json
//     这里校验「改 JSON 就能改前后端」所依赖的契约，漏了都是静默错：
//       · name 重复 -> 选神器时永远选到第一个
//       · type=special 却没 bodies -> 界面上没有体型按钮，插不进链
//       · bodies[*].coord 不在 coords.json -> 运行时点不到（missing 后跳过）
//       · steps 里的 token 认不出 -> dsl.py 记 missing 不执行
// ------------------------------------------------------------
section('8c. 神器清单 JSON：type/bodies/coord/dsl 契约');

const ART_JSON_PATH = path.join(ROOT, 'static', 'data', 'artifact.json');
let artJson = null;
try {
    artJson = JSON.parse(fs.readFileSync(ART_JSON_PATH, 'utf8'));
    ok(Array.isArray(artJson.artifacts), 'data/artifact.json 有 artifacts 数组');
} catch (e) {
    ok(false, '读取 static/data/artifact.json 失败：' + e.message);
}

// 坐标表（agent 那边）—— bodies[*].coord 必须能在里面找到
let COORDS = {};
try {
    const cp = path.join(ROOT, '..', '..', 'agent', 'assets', 'resource', 'coords.json');
    COORDS = JSON.parse(fs.readFileSync(cp, 'utf8'));
} catch (e) {
    ok(false, '读取 agent/assets/resource/coords.json 失败：' + e.message);
}
const hasCoord = function (k) {
    if (!k) return false;
    // dsl.py 的 _coord_any：先原名、再带「神器_初始化_」前缀
    return (k in COORDS) || (('神器_初始化_' + k) in COORDS);
};

if (artJson && Array.isArray(artJson.artifacts)) {
    const names = [];
    const ens = [];

    artJson.artifacts.forEach(function (a) {
        const nm = String((a && a.name) || '').trim();
        const en = String((a && a.en) || '').trim();
        ok(!!nm && !!en, '神器条目有 name/en（' + (nm || '??') + '）');
        if (nm) {
            ok(names.indexOf(nm) === -1, '神器中文名不重复：' + nm);
            names.push(nm);
        }
        if (en) {
            ok(ens.indexOf(en) === -1, '神器英文代号不重复：' + en);
            ens.push(en);
        }
        const tp = String((a && a.type) || '');
        ok(['click', 'swipe', 'hold', 'special'].indexOf(tp) !== -1,
            '神器「' + nm + '」type 合法（' + tp + '）');

        if (tp === 'special') {
            const bodies = a.bodies;
            ok(bodies && typeof bodies === 'object' && Object.keys(bodies).length > 0,
                'special 神器「' + nm + '」配了 bodies（否则界面没有子模式按钮）');
            if (bodies && typeof bodies === 'object') {
                Object.keys(bodies).forEach(function (bk) {
                    const b = bodies[bk] || {};
                    ok(!!b.label, '「' + nm + '」子模式 ' + bk + ' 有 label');
                    ok(!!b.coord, '「' + nm + '」子模式 ' + bk + ' 有 coord');
                    ok(hasCoord(b.coord),
                        '「' + nm + '」子模式 ' + bk + ' 的坐标「' + b.coord + '」在 coords.json 里');
                    // ★ 2026-12-10：dsl 是**完整可粘的 custom_action_param**
                    //   （不再有 @pos/@body 那种自创 token）。
                    if (b.dsl !== undefined) {
                        ok(typeof b.dsl === 'string' && b.dsl.trim().length > 0,
                            '「' + nm + '」' + bk + ' 的 dsl 是非空字符串');
                        const segs = String(b.dsl).split(';').filter(function (s) { return s.trim(); });
                        ok(segs.length > 0, '「' + nm + '」' + bk + ' 的 dsl 至少一条动作');
                        segs.forEach(function (s) {
                            const t = s.trim();
                            // 必须是 BatchSwipe 认识的写法：click:/swipe:/sleep:/multi:/timed_wave:
                            ok(/^(click|swipe|sleep|multi|timed_wave):/.test(t),
                                '「' + nm + '」' + bk + ' 的 dsl 片段「' + t + '」是合法动作');
                            // click:/swipe: 里写的坐标键必须真实存在
                            if (/^click:/.test(t)) {
                                const k = t.slice(6).trim();
                                ok(hasCoord(k), '「' + nm + '」' + bk + ' 的 dsl 坐标「' + k + '」在 coords.json 里');
                            }
                        });
                        // 不许再出现 @pos / @body 这种占位 token
                        ok(b.dsl.indexOf('@pos') === -1 && b.dsl.indexOf('@body') === -1,
                            '「' + nm + '」' + bk + ' 的 dsl 不含 @pos/@body 占位符');
                    }
                    if (b.steps !== undefined) {
                        ok(false, '「' + nm + '」' + bk + ' 不该再有 steps 字段（已统一为 dsl）');
                    }
                    // ★ 2026-12-10 晚：子模式按钮图标的**图片路径索引** bodies[k].img。
                    //   写错 = 界面上一个破图（且没有任何报错），所以这里对着磁盘查一遍。
                    //   不写是合法的 -> 退回老规矩 <en>/bodytype/<k>.webp，那也要能查到。
                    const _imgRel = (typeof b.img === 'string' && b.img.trim())
                        ? b.img.trim()
                        : ('static/artifact/' + en + '/bodytype/' + bk + '.webp');
                    const _imgAbs = path.join(ROOT, _imgRel);
                    ok(fs.existsSync(_imgAbs),
                        '「' + nm + '」子模式 ' + bk + ' 的图标「' + _imgRel + '」文件存在'
                        + (b.img ? '' : '（未写 img，按 <en>/bodytype/<key>.webp 兜底）'));
                    // 路径必须相对 static/（页面里统一加前导 '/' 访问）
                    ok(_imgRel.indexOf('static/') === 0,
                        '「' + nm + '」子模式 ' + bk + ' 的图标路径以 static/ 开头');
                });
            }
        } else if (a.bodies) {
            ok(false, '非 special 神器「' + nm + '」不该有 bodies（不会生效）');
        }
    });
    ok(names.length >= 30, '神器条数合理（' + names.length + ' 条）');
}

// ============================================================
// 8d）★ 2026-12-11：地图格子机制外置到 static/data/mech.json
//     这里校验「改 JSON 就能改棋盘」所依赖的契约，全是**静默错**：
//       · 世界名不在 data/worlds.json 里 -> 永远选不到那个世界，机制格永远不画
//       · cells 用了没在 types 里登记的类型 -> 40 只 warn 一句，格子空白
//       · 坐标越界（行 1-5 / 列 1-9）-> 那条静默丢弃
//       · 类型没有对应的 .cell.mech-bg-<类型> 样式 -> 有类名没颜色，看不出来
// ============================================================
section('8d. 地图机制 JSON：世界名 / 类型 / 坐标 / CSS 契约');

const MECH_JSON_PATH = path.join(ROOT, 'static', 'data', 'mech.json');
let mechJson = null;
try {
    mechJson = JSON.parse(fs.readFileSync(MECH_JSON_PATH, 'utf8'));
    ok(!!mechJson && typeof mechJson === 'object', 'data/mech.json 是对象');
} catch (e) {
    ok(false, '读取 static/data/mech.json 失败：' + e.message);
}

// 世界名白名单 = data/worlds.json（40 的 worlds 键必须都在里面）
let WORLD_NAMES = [];
try {
    const wj = JSON.parse(fs.readFileSync(path.join(ROOT, 'static', 'data', 'worlds.json'), 'utf8'));
    WORLD_NAMES = (wj.worlds || []).map(function (w) { return w && w.name; }).filter(Boolean);
    ok(WORLD_NAMES.length > 0, 'data/worlds.json 读到了 ' + WORLD_NAMES.length + ' 个世界名');
} catch (e) {
    ok(false, '读取 static/data/worlds.json 失败：' + e.message);
}

if (mechJson) {
    const types = (mechJson.types && typeof mechJson.types === 'object') ? mechJson.types : {};
    const worlds = (mechJson.worlds && typeof mechJson.worlds === 'object') ? mechJson.worlds : {};
    const typeKeys = Object.keys(types);
    ok(typeKeys.length > 0, 'mech.json 有 types 段（' + typeKeys.length + ' 种机制）');

    // 每种类型都要有 CSS 类，否则「有类名没样式」
    typeKeys.forEach(function (t) {
        ok(css.indexOf('.cell.mech-bg-' + t) !== -1,
            'base.css 里有 .cell.mech-bg-' + t + '（否则机制格没颜色）');
        ok(types[t] && typeof types[t].label === 'string' && types[t].label,
            'mech types「' + t + '」有 label（悬停说明）');
    });

    const worldKeys = Object.keys(worlds);
    ok(worldKeys.length > 0, 'mech.json 有 worlds 段（' + worldKeys.length + ' 个世界）');

    let cellTotal = 0;
    worldKeys.forEach(function (w) {
        // 世界名必须能在 worlds.json 里选到
        ok(WORLD_NAMES.indexOf(w) !== -1,
            'mech 世界「' + w + '」在 data/worlds.json 里（否则永远选不到）');
        const m = worlds[w] || {};
        ok(Array.isArray(m.cells), 'mech 世界「' + w + '」有 cells 数组');
        (m.cells || []).forEach(function (c) {
            cellTotal++;
            if (!Array.isArray(c) || c.length < 3) {
                ok(false, '「' + w + '」的格子不是 [行,列,类型]：' + JSON.stringify(c));
                return;
            }
            const r = Number(c[0]), col = Number(c[1]), tp = String(c[2]);
            ok(r >= 1 && r <= 5 && col >= 1 && col <= 9,
                '「' + w + '」坐标不越界（行 1-5 / 列 1-9）：' + JSON.stringify(c));
            ok(!!types[tp],
                '「' + w + '」用的类型「' + tp + '」已在 types 里登记');
        });
    });
    ok(cellTotal > 0, 'mech.json 至少登记了一格机制（共 ' + cellTotal + ' 格）');

    // 已校对（verified:true）的世界必须真的给了格子，否则等于白标
    worldKeys.forEach(function (w) {
        const m = worlds[w] || {};
        if (m.verified === true) {
            ok((m.cells || []).length > 0,
                'mech 世界「' + w + '」标了 verified:true，就必须有格子');
        }
    });
}

// 40 必须只读 data/ 新路径（旧 static/mech.json 已于 2026-12-11 删除）
const MECH_SRC = J('40-jobset-mech.js');
ok(/\/static\/data\/mech\.json/.test(MECH_SRC),
    '40-jobset-mech.js 读的是新路径 /static/data/mech.json');
ok(MECH_SRC.indexOf("'/static/mech.json'") === -1,
    '40-jobset-mech.js 不再引用已删除的旧路径 /static/mech.json（别留死兜底）');

// ============================================================
// 8e）★ 2026-12-11：植物信息外置到 static/data/plants.json
//     「加新植物只填 JSON + 丢一张 webp」所依赖的契约，全是**静默错**：
//       · img 指向的 webp 不存在 -> 界面上一个破图（onerror 藏掉，等于没图）
//       · rarity 不在 refs.json 的 plantRarity 里 -> 卡背图永远退回白卡
//       · rare 与 rarity 对不上 -> 同一植物两处显示不同品质
//       · en / name 重复 -> 选植物时永远选到第一个
// ============================================================
section('8e. 植物清单 JSON：img / rarity / rare 契约');

const PLANTS_JSON_PATH = path.join(ROOT, 'static', 'data', 'plants.json');
let plantsJson = null;
try {
    const rawP = JSON.parse(fs.readFileSync(PLANTS_JSON_PATH, 'utf8'));
    plantsJson = Array.isArray(rawP) ? rawP : (rawP && rawP.plants);
    ok(Array.isArray(plantsJson), 'data/plants.json 是数组（或 {plants:[...]}）');
} catch (e) {
    ok(false, '读取 static/data/plants.json 失败：' + e.message);
}

// 品质表（refs.json 的 plantRarity + cardBg）
let REFS = {};
try {
    REFS = JSON.parse(fs.readFileSync(path.join(ROOT, 'static', 'data', 'refs.json'), 'utf8'));
} catch (e) {
    ok(false, '读取 static/data/refs.json 失败：' + e.message);
}
const PRARITY = (REFS && REFS.plantRarity && typeof REFS.plantRarity === 'object') ? REFS.plantRarity : {};
const PRARITY_KEYS = Object.keys(PRARITY);
ok(PRARITY_KEYS.length > 0, 'refs.json 有 plantRarity（品质 -> 序号/配色）');

// 品质序号必须唯一且从 0 起连续（否则卡背图串档）
(function () {
    const rares = PRARITY_KEYS.map(function (k) { return PRARITY[k] && PRARITY[k].rare; })
        .filter(function (n) { return typeof n === 'number'; })
        .sort(function (a, b) { return a - b; });
    ok(rares.length === PRARITY_KEYS.length, 'plantRarity 每档都有数字 rare');
    ok(new Set(rares).size === rares.length, 'plantRarity 的 rare 序号不重复');
    ok(rares.length > 0 && rares[0] === 0, 'plantRarity 的 rare 从 0 起');
    ok(rares.every(function (n, i) { return n === i; }), 'plantRarity 的 rare 连续（0..' + (rares.length - 1) + '）');
    // rarities 与 plantRarity 必须同集合（一个排序用、一个查序号用，缺一个就静默失效）
    const rarities = Array.isArray(REFS.rarities) ? REFS.rarities : [];
    ok(JSON.stringify(rarities.slice().sort()) === JSON.stringify(PRARITY_KEYS.slice().sort()),
        'refs.json 的 rarities 与 plantRarity 的键完全一致');
})();

// 卡背图路径模板
(function () {
    const tpl = (REFS.cardBg && typeof REFS.cardBg.path === 'string') ? REFS.cardBg.path : '';
    ok(!!tpl && tpl.indexOf('{rare}') !== -1,
        'refs.json 的 cardBg.path 含 {rare} 占位符（' + (tpl || '缺') + '）');
    // 每档都要有真实存在的卡背图
    PRARITY_KEYS.forEach(function (k) {
        const n = PRARITY[k] && PRARITY[k].rare;
        const rel = String(tpl).replace('{rare}', String(n));
        ok(fs.existsSync(path.join(ROOT, rel)),
            '品质「' + k + '」(rare=' + n + ') 的卡背图存在：' + rel);
    });
})();

if (Array.isArray(plantsJson)) {
    const names = [], ens = [];
    let imgMissing = 0, badRarity = 0, rareMismatch = 0;
    const missingImgs = [], badRarities = [], mismatches = [];

    plantsJson.forEach(function (p) {
        const nm = String((p && p.name) || '').trim();
        const en = String((p && p.en) || '').trim();
        if (nm) {
            if (names.indexOf(nm) !== -1) ok(false, '植物中文名重复：' + nm);
            names.push(nm);
        }
        if (en) {
            if (ens.indexOf(en) !== -1) ok(false, '植物英文名重复：' + en);
            ens.push(en);
        }
        // img 必须指向真实文件（写错 = 界面上一个没有报错的破图）
        const img = String((p && p.img) || '').trim();
        if (!img || !fs.existsSync(path.join(ROOT, img))) {
            imgMissing++;
            if (missingImgs.length < 5) missingImgs.push(nm + ' -> ' + (img || '(空)'));
        }
        // rarity 必须在 plantRarity 里（否则卡背图退回白卡，看不出错）
        const rar = String((p && p.rarity) || '').trim();
        if (PRARITY_KEYS.length && PRARITY_KEYS.indexOf(rar) === -1) {
            badRarity++;
            if (badRarities.length < 5) badRarities.push(nm + ' -> ' + (rar || '(空)'));
        }
        // rare 必须与 rarity 查出来的一致（两处不一致 = 同植物两种品质显示）
        if (PRARITY[rar] && typeof p.rare === 'number' && p.rare !== PRARITY[rar].rare) {
            rareMismatch++;
            if (mismatches.length < 5) mismatches.push(nm + ' rarity=' + rar + ' rare=' + p.rare
                + '（应为 ' + PRARITY[rar].rare + '）');
        }
    });

    ok(plantsJson.length >= 300, '植物条数合理（' + plantsJson.length + ' 条）');
    ok(imgMissing === 0, '全部植物的 img 文件都存在'
        + (imgMissing ? '（缺 ' + imgMissing + ' 条：' + missingImgs.join('；') + '）' : ''));
    ok(badRarity === 0, '全部植物的 rarity 都在 refs.json 的 plantRarity 里'
        + (badRarity ? '（' + badRarities.join('；') + '）' : ''));
    ok(rareMismatch === 0, '全部植物的 rare 与 rarity 查表结果一致'
        + (rareMismatch ? '（' + mismatches.join('；') + '）' : ''));
}

// 编辑器 / 后端必须读新路径
ok(/\/static\/data\/plants\.json|'data\/plants\.json'/.test(J('27e-jobset-hotkeys.js'))
    || /\/plants/.test(J('27e-jobset-hotkeys.js')),
    '27e 的 jobLoadPlants 仍走 /plants 接口（数据由后端读 data/plants.json）');
const PVZ_SRC = (function () {
    let out = '';
    ['pvz.py', 'pvz_android.py'].forEach(function (f) {
        try { out += fs.readFileSync(path.join(ROOT, '..', '..', 'game_assist_tools', 'endless_setup', f), 'utf8'); }
        catch (e) { /* 缺一个就少一份契约 */ }
    });
    return out;
})();
ok(/data\/plants\.json/.test(PVZ_SRC),
    'pvz.py / pvz_android.py 读 data/plants.json');
// 旧 static/plants.json 已于 2026-12-11 删除，后端不许再留兜底引用。
//   ⚠️ 只查**真正打开文件的那一行**（os.path.join(...)），注释/docstring 里写
//      历史沿革（「从 static/plants.json 搬来」）是允许的，不算违规。
const oldPathOpen = PVZ_SRC.split('\n').filter(function (ln) {
    if (ln.indexOf('os.path.join') === -1) return false;
    if (ln.indexOf('plants.json') === -1) return false;
    return ln.indexOf('data') === -1;      // 不含 data 的才是不带子目录的旧路径
});
ok(oldPathOpen.length === 0,
    '后端不再用 os.path.join 打开已删除的旧路径 static/plants.json'
    + (oldPathOpen.length ? '（违规行：' + oldPathOpen[0].trim() + '）' : ''));
ok(!fs.existsSync(path.join(ROOT, 'static', 'plants.json')),
    '旧 static/plants.json 已删除（数据只在 data/ 一处）');

// 品质映射的唯一出口必须在 38（别在别处又写一份 RARITY_TO_RARE）
const NOTES_SRC = J('38-jobset-notes.js');
ok(/function\s+jobPlantRare\s*\(/.test(NOTES_SRC), '38 里定义了 jobPlantRare()（品质序号唯一出口）');
ok(/function\s+jobCardBgPath\s*\(/.test(NOTES_SRC), '38 里定义了 jobCardBgPath()（卡背图路径唯一出口）');
ok(/function\s+jobRarityToRare\s*\(/.test(NOTES_SRC), '38 里定义了 jobRarityToRare()（品质名查序号）');

// 全仓不许再有手拼卡背图的写法，也不许再有第二份品质->序号表
let hardCodedBg = [];
jsFiles.forEach(function (f) {
    const src = js[f] || '';
    // 允许 38 里的默认模板常量本身
    if (f === '38-jobset-notes.js') return;
    if (src.indexOf("'static/card_bg/rare_' +") !== -1 || src.indexOf('"static/card_bg/rare_" +') !== -1) {
        hardCodedBg.push(f);
    }
});
ok(hardCodedBg.length === 0, '没有文件再手拼 static/card_bg/rare_<n> 路径'
    + (hardCodedBg.length ? '（违规：' + hardCodedBg.join('、') + '）' : ''));

let dupRarityMap = [];
jsFiles.forEach(function (f) {
    if (f === '38-jobset-notes.js') return;
    const src = js[f] || '';
    if (/const\s+RARITY_TO_RARE\s*=/.test(src)) dupRarityMap.push(f);
});
ok(dupRarityMap.length === 0, '没有第二份 RARITY_TO_RARE 常量'
    + (dupRarityMap.length ? '（违规：' + dupRarityMap.join('、') + '）' : ''));

// ============================================================
// 9）段字段的**跨语言契约**（编辑器写 ↔ agent/jobset/dsl.py 读）
//    ★ 段是编辑器写、Python 读的共享格式。任何一边改字段名，
//      另一边就会**静默读不到**（编译出来的动作少一截，运行时才炸）。
//      这条检查就是「改名必须两边一起改」的门禁。
//    ★ P0 把 picked 下标换成 sids 时，**必须先在这里加上 sids 再动代码**。
// ============================================================
section('9. 段字段跨语言契约（编辑器 ⟷ dsl.py）');

const STEPS_SRC = J('27a-jobset-steps.js');
const PY_DSL = (function () {
    let out = '';
    ['dsl.py', 'compile.py'].forEach(function (f) {
        try {
            out += fs.readFileSync(path.join(ROOT, '..', '..', 'agent', 'jobset', f), 'utf8');
        } catch (e) { /* 缺一个就少一份契约，下面的断言会红 */ }
    });
    return out;
})();
ok(!!PY_DSL, '读到 agent/jobset/dsl.py + compile.py（跨语言契约的另一端）');

const SEG_CONTRACT = ['key', 'from', 'to', 'ms', 'slot', 'times', 'comboMs', 'comboWatch', 'noint'];
SEG_CONTRACT.forEach(function (k) {
    const inPy = PY_DSL.indexOf('"' + k + '"') !== -1 || PY_DSL.indexOf("'" + k + "'") !== -1;
    ok(inPy, 'Python 侧（dsl.py / compile.py）里仍在读段字段「' + k + '」');
    ok(new RegExp('\\b' + k + '\\b').test(STEPS_SRC),
        '编辑器 27a 里仍有段字段「' + k + '」（改名要两边一起改，否则 Python 静默读不到）');
});

// ============================================================
// 10）「有机」前端（HANDOFF §10.25）：门控 / 分层 / 隐式 DOM 契约
//    这一层是**可选皮肤**（默认经典、切换后刷新生效）。三类「漏了就静默坏」：
//      ① 门控：每个有机文件自检、44 反向自检 —— 漏一个是两套手机壳同时装配；
//      ② 分层：organic.css 只准由 17 注入 —— 漏了经典界面会被一起改掉；
//      ③ DOM 契约：有机层按 id 找既有节点，改名不会报错，只会悄悄不工作。
// ============================================================
section('10. 有机前端：门控 / 分层 / 隐式 DOM 契约');

const MODE_SRC = J('17-frontend-mode.js');
ok(!!MODE_SRC, '17-frontend-mode.js 存在（门控唯一出口）');
ok((ALL_JS.match(/function\s+jobFrontendIsOrganic\s*\(/g) || []).length === 1,
    'jobFrontendIsOrganic() 全仓恰好 1 处定义');
ok(/return 'classic'/.test(MODE_SRC), '默认模式是 classic（2026-12-05 用户定）');
ok(!/<link[^>]+organic\.css/.test(html),
    'index.html 里没有 organic.css 的 <link>（否则经典模式也吃到覆盖样式）');
ok(css.indexOf('#orbStage') === -1 && css.indexOf('#obRuler') === -1,
    'base.css 里没有混进有机层样式（只准待在 organic.css）');
ok(/jobFrontendIsOrganic\s*\(\)/.test(M44),
    '44 里有反向门控（有机模式下不装配经典手机壳）');

// CSS 必须覆盖有机层 JS 要建出来的节点（缺一条 = 元素建出来却没样式）
['#orbStage', '#obRuler', '#obDial', '#mTop', '#mDock', '#mSlotSheet', '#mToast'].forEach(function (id) {
    ok(organicCss.indexOf(id) !== -1, 'organic.css 覆盖 ' + id);
});

// 有机层的每个 JS 文件都必须自检门控（分步落地中：没落的文件跳过并明说）
['48-organic-core.js', '49-organic-sequence.js', '50-organic-loader.js', '51-organic-mobile.js'].forEach(function (f) {
    if (!js[f]) { console.log('  ⏭  ' + f + ' 尚未落地（分步接入中，暂不门禁）'); return; }
    ok(/jobFrontendIsOrganic\s*\(\)/.test(js[f]), f + ' 里有门控（经典模式必须直接 return）');
});

console.log(fails ? ('\n❌ 有 ' + fails + ' 条断言失败') : '\n✅ 全部通过（静态登记检查）');
process.exit(fails ? 1 : 0);

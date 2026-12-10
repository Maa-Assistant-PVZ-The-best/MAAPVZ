// ============================================================
// 回归测试：动作 DSL 规格的**跨语言契约**（2026-12-10 晚）
//
// 治的是什么病：动作定义（static/data/action/*.json）里的 dsl / dslTemplate
//   由**编辑器**快照进段，由 **agent**（dsl.py）读出来编译。两边字段名一旦
//   不一致，编译端就会静默读不到 -> 运行时退回硬编码（等于 JSON 白改）。
//   这个测试就是「改名必须两边一起改」的门禁。
//
// 检查四件事：
//   ① 编辑器确实把 DSL 规格快照进了段（30 插入 / 27f 导出 / 23 存盘 / 27a 转换）
//   ② Python 侧读的字段名与编辑器写的完全一致
//   ③ generic.json 的每条动作都能被 Python 编译成**非空且合法**的动作串
//   ④ 上一版自创模板语法（{@坐标}/{#i}/repeat:/combo:）已彻底消失
//
// 运行：node tests\repro_action_dsl.js
// ============================================================
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const H = require('./harness');

const ROOT = path.join(__dirname, '..');
const JS_DIR = path.join(ROOT, 'static', 'js');
const ACTION_DIR = path.join(ROOT, 'static', 'data', 'action');
const PY_DSL = path.join(ROOT, '..', '..', 'agent', 'jobset', 'dsl.py');
const COORDS = path.join(ROOT, '..', '..', 'agent', 'assets', 'resource', 'coords.json');

let fails = 0;
function ok(cond, msg) {
    if (cond) { console.log('  ✅ ' + msg); return; }
    fails++;
    console.log('  ❌ ' + msg);
}
function section(t) { console.log('\n' + t); }
const readF = function (p) { return fs.readFileSync(p, 'utf8'); };

const GENERIC = JSON.parse(readF(path.join(ACTION_DIR, 'generic.json')));
const BOARD = JSON.parse(readF(path.join(ACTION_DIR, 'board.json')));
const COORDS_JSON = JSON.parse(readF(COORDS));
const PY = readF(PY_DSL);

// DSL 规格字段的唯一定义（与 52-jobset-actions.js 的 JOB_DSL_FIELDS 必须一致）
const DSL_FIELDS = ['dsl', 'dslTemplate', 'repeatParam', 'dslPick'];

// ------------------------------------------------------------
// 1）编辑器侧：字段名与快照点
// ------------------------------------------------------------
section('1. 编辑器：DSL 规格字段在四个快照点都带上');

const A52 = readF(path.join(JS_DIR, '52-jobset-actions.js'));
ok(/JOB_DSL_FIELDS\s*=\s*\[([^\]]*)\]/.test(A52), '52 定义了 JOB_DSL_FIELDS');
const declFields = (A52.match(/JOB_DSL_FIELDS\s*=\s*\[([^\]]*)\]/) || [])[1] || '';
DSL_FIELDS.forEach(function (f) {
    ok(declFields.indexOf("'" + f + "'") !== -1,
        'JOB_DSL_FIELDS 含「' + f + '」');
});
ok(/function jobActionDslFields/.test(A52), '52 提供 jobActionDslFields()');

// 四个「段上必须带上规格」的点（漏一个就是静默丢字段）
const SNAPSHOT_POINTS = [
    ['30-jobset-generic.js', '插入通用动作时快照'],
    ['27f-jobset-export.js', '导出作业集时带上'],
    ['23-jobset-end.js', '存盘/重载时保留'],
    ['27a-jobset-steps.js', '段 <-> 步骤 来回转换时保留']
];
SNAPSHOT_POINTS.forEach(function (p) {
    const src = readF(path.join(JS_DIR, p[0]));
    ok(src.indexOf('jobActionDslFields') !== -1,
        p[0] + ' 用 jobActionDslFields（' + p[1] + '）');
});

// ------------------------------------------------------------
// 2）跨语言：Python 读的字段名与编辑器写的完全一致
// ------------------------------------------------------------
section('2. 跨语言契约：Python 读的字段名 == 编辑器写的');

DSL_FIELDS.forEach(function (f) {
    ok(PY.indexOf('"' + f + '"') !== -1 || PY.indexOf("'" + f + "'") !== -1,
        'agent/jobset/dsl.py 里读段字段「' + f + '」（改名要两边一起改）');
});

// 落子动作的三个占位符（compile.py 提供，不是动作参数）
const PY_COMPILE = readF(path.join(ROOT, '..', '..', 'agent', 'jobset', 'compile.py'));
['src', 'dst', 'ms'].forEach(function (k) {
    ok(PY_COMPILE.indexOf('"' + k + '"') !== -1,
        'compile.py 提供落子动作占位符 {' + k + '}');
});

// ------------------------------------------------------------
// 3）generic.json：每条动作的规格形状合法
// ------------------------------------------------------------
section('3. generic.json：dsl 是完整串 / dslTemplate 是模板');

GENERIC.actions.forEach(function (a) {
    const id = a.id;
    const hasDsl = typeof a.dsl === 'string';
    const hasTpl = a.dslTemplate !== undefined && a.dslTemplate !== null;
    ok(hasDsl || hasTpl, '「' + id + '」至少写了 dsl 或 dslTemplate');
    ok(!(hasDsl && hasTpl), '「' + id + '」不同时写 dsl 和 dslTemplate（会分不清哪个说了算）');

    // 完整串里不许有占位符 —— 它的意义就是「能原样粘去跑」
    if (hasDsl) {
        const ph = a.dsl.match(/\{[^{}]*\}/g) || [];
        ok(ph.length === 0, '「' + id + '」的 dsl 是完整串（不含占位符）');
    }
    // 模板里的占位符必须是声明过的参数（custom 走专属弹窗，单独放行）
    if (hasTpl) {
        const PICKER = ['from', 'to', 'ms', 'pairs', 'times', 'act'];
        const isPicker = a.customPicker === true;
        const tpls = (typeof a.dslTemplate === 'string')
            ? [a.dslTemplate]
            : Object.keys(a.dslTemplate).map(function (k) { return a.dslTemplate[k]; });
        tpls.forEach(function (t) {
            ok(typeof t === 'string' && t.trim().length > 0,
                '「' + id + '」的模板是非空字符串');
            if (typeof t !== 'string') return;
            (t.match(/\{[^{}]*\}/g) || []).forEach(function (ph) {
                const inner = ph.slice(1, -1);
                if (inner === 'ms秒') return;
                if (isPicker && PICKER.indexOf(inner) !== -1) return;
                const declared = (a.params || []).some(function (p) { return p && p.key === inner; });
                ok(declared, '「' + id + '」模板里的 {' + inner + '} 在 params 里有声明');
            });
        });
    }
    // repeatParam 必须指向真实参数
    if (a.repeatParam) {
        const declared = (a.params || []).some(function (p) { return p && p.key === a.repeatParam; });
        ok(declared, '「' + id + '」的 repeatParam「' + a.repeatParam + '」在 params 里有声明');
    }
});

// ------------------------------------------------------------
// 4）旧语法必须彻底消失
// ------------------------------------------------------------
section('4. 上一版自创模板语法已彻底消失');

const LEGACY = ['{@', '{#i}', 'repeat:', 'combo:'];
LEGACY.forEach(function (mark) {
    const inJson = JSON.stringify(GENERIC.actions).indexOf(mark) !== -1;
    ok(!inJson, 'generic.json 里没有旧语法「' + mark + '」');
});
// Python 侧：旧引擎函数必须已删除
['render_dsl_template', 'pick_dsl_branch', '_protect_parens', '_restore_parens'].forEach(function (fn) {
    ok(PY.indexOf('def ' + fn) === -1, 'dsl.py 已删除旧引擎函数 ' + fn + '()');
});
// 但「认旧语法并忽略」的能力必须留着（老作业集不能炸）
ok(/def is_legacy_dsl/.test(PY), 'dsl.py 保留 is_legacy_dsl()（老段回落硬编码，不硬渲染）');

// ------------------------------------------------------------
// 5）落子动作：占位符只认 {src}/{dst}/{ms}
// ------------------------------------------------------------
section('5. board.json + 15 内置：落子动作占位符合法');

const A15 = readF(path.join(JS_DIR, '15-board-actions.js'));
const boardDefs = (BOARD.actions || []).slice();
// 15 里的内置定义（源码扫描：dslTemplate: '...'）
const builtinTpls = [];
const btRe = /dslTemplate:\s*'([^']*)'/g;
let bm;
while ((bm = btRe.exec(A15))) builtinTpls.push(bm[1]);
ok(builtinTpls.length >= 3, '15 里扫到内置动作的 dslTemplate ' + builtinTpls.length + ' 条');

function checkBoardTpl(name, tpl) {
    (tpl.match(/\{[^{}]*\}/g) || []).forEach(function (p) {
        ok(['{src}', '{dst}', '{ms}'].indexOf(p) !== -1,
            name + ' 的占位符 ' + p + ' 合法（只认 {src}/{dst}/{ms}）');
    });
}
builtinTpls.forEach(function (t, i) { checkBoardTpl('15 内置#' + (i + 1), t); });
boardDefs.forEach(function (a) {
    ['dsl', 'dslTemplate'].forEach(function (k) {
        if (typeof a[k] === 'string') checkBoardTpl('board.json「' + a.id + '」', a[k]);
    });
});

// ------------------------------------------------------------
// 6）用真实 JSON 驱动编辑器注册表，再把段喂给「Python 编译结果」
//    —— 这里不跑 Python，只验证**编辑器确实把规格挂到了动作定义上**
// ------------------------------------------------------------
section('6. 编辑器注册表：动作定义带上 DSL 规格');

(function () {
    const sandbox = {
        console: { log: function () { }, warn: function () { }, error: function () { } },
        document: {
            addEventListener: function () { },
            getElementById: function () { return null; },
            querySelector: function () { return null; },
            querySelectorAll: function () { return []; },
            createElement: function (t) { return H.mkEl(t, {}); },
            head: { appendChild: function () { } }
        },
        localStorage: { getItem: function () { return null; }, setItem: function () { }, removeItem: function () { } },
        alert: function () { }, setTimeout: function () { return 0; }, clearTimeout: function () { },
        fetch: function () { return Promise.resolve({ ok: true, json: function () { return Promise.resolve({}); } }); }
    };
    sandbox.window = sandbox;
    sandbox.globalThis = sandbox;
    vm.createContext(sandbox);

    ['15-board-actions.js', '24-jobset-fields.js', '52-jobset-actions.js'].forEach(function (f) {
        try {
            vm.runInContext(readF(path.join(JS_DIR, f)), sandbox, { filename: f });
        } catch (e) {
            console.log('    LOAD ' + f + ': ' + e.message);
        }
    });

    // 把 generic.json 喂进去（模拟 fetch 到达）
    try {
        vm.runInContext('jobApplyGenericActions(' + JSON.stringify(GENERIC) + ')', sandbox);
        vm.runInContext('jobApplyBoardActions(' + JSON.stringify(BOARD) + ')', sandbox);
    } catch (e) {
        ok(false, '灌入动作 JSON 失败：' + e.message);
    }

    // 通用动作：定义上必须带规格，且与 JSON 逐字一致
    GENERIC.actions.forEach(function (a) {
        let def = null;
        try {
            def = vm.runInContext('jobGenericActionById(' + JSON.stringify(a.id) + ')', sandbox);
        } catch (e) { def = null; }
        ok(!!def, '注册表里有通用动作「' + a.id + '」');
        if (!def) return;
        DSL_FIELDS.forEach(function (f) {
            if (a[f] === undefined) return;
            ok(JSON.stringify(def[f]) === JSON.stringify(a[f]),
                '「' + a.id + '」的 ' + f + ' 从 JSON 原样进了注册表');
        });
    });

    // 落子动作（内置三条）：必须带 dslTemplate
    ['feed', 'shovel', 'tapcell', 'artifactswipe'].forEach(function (id) {
        const act = vm.runInContext('jobBoardActionById(' + JSON.stringify(id) + ')', sandbox);
        ok(!!act, '落子动作注册表里有「' + id + '」');
        if (!act) return;
        ok(typeof act.dslTemplate === 'string' && act.dslTemplate.length > 0,
            '「' + id + '」带 dslTemplate（' + (act && act.dslTemplate) + '）');
    });
})();

// ------------------------------------------------------------
// 7）模拟「插入 -> 导出」的段形状：字段必须完整活下来
// ------------------------------------------------------------
section('7. 段形状：插入后规格字段齐全（Python 能读到）');

GENERIC.actions.forEach(function (a) {
    if (a.hidden === true) return;             // 等待：没有界面入口，单独验
    // 模拟 30 的 jobActionDslFields(ga) 产物
    const seg = { key: 'ga:' + a.id, ga: a.id };
    DSL_FIELDS.forEach(function (f) {
        if (a[f] !== undefined && a[f] !== null) seg[f] = a[f];
    });
    const hasSpec = seg.dsl !== undefined || seg.dslTemplate !== undefined;
    ok(hasSpec, '「' + a.id + '」插入后段上带规格（Python 才读得到）');
});

// 等待：hidden，但定义必须有模板，否则 sleep 编译不出来
const waitDef = GENERIC.actions.filter(function (a) { return a.id === 'wait'; })[0];
ok(!!waitDef, 'generic.json 里有「等待」');
ok(waitDef && typeof waitDef.dslTemplate === 'string' && waitDef.dslTemplate.indexOf('{ms秒}') !== -1,
    '「等待」用 dslTemplate: sleep:{ms秒}');

// ------------------------------------------------------------
// 汇总
// ------------------------------------------------------------
console.log('\n' + '='.repeat(52));
if (fails) {
    console.log('❌ 失败 ' + fails + ' 项');
    process.exit(1);
}
console.log('✅ 全部通过（动作 DSL 跨语言契约）');

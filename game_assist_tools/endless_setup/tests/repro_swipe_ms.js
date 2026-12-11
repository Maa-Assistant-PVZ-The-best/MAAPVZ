// ============================================================
// 回归测试：滑动时长 = **每一步**的参数（2026-12-03）
//
// 治的是什么病：以前只有一个作业集级 swipeMs，⚙ 里改一次就让所有滑动
//   一起变（而且滑飞弹 / 自定义滑动根本不听它）。现在：
//     ① 滑动段各自带 ms，不同 ms 的相邻同槽步骤**不许合并**成一段；
//     ② 存盘 → 读回，每一步的 ms 都回得来；
//     ③ 导出（jobBuildChain）把段上的 ms 原样带给 agent；
//     ④ 作业集级「总水阀」已删除（2026-12-06）：缺省固定 80ms，不再往用户段里
//        固化任何值；空值（''/null/非法）一律当「没设置」，绝不变成 0。
//
// 运行：node tests\repro_swipe_ms.js
// ============================================================
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const H = require('./harness');   // 公共假 DOM
const JS_DIR = path.join(__dirname, '..', 'static', 'js');

let fails = 0;
function ok(cond, msg) {
    if (cond) { console.log('  ✅ ' + msg); return; }
    fails++;
    console.log('  ❌ ' + msg);
}
function eq(a, b, msg) {
    ok(JSON.stringify(a) === JSON.stringify(b), msg + '（实际=' + JSON.stringify(a) + '，期望=' + JSON.stringify(b) + '）');
}

function mkSandbox() {
    const els = {};
    const mkEl = H.mkEl;
    const sandbox = {
        console,
        document: {
            addEventListener: function () { },
            getElementById: function (id) { return els[id] || null; },
            querySelector: function () { return null; },
            querySelectorAll: function () { return []; },
            createElement: function (t) { return mkEl(t, els); },
            head: { appendChild: function () { } },
        },
        localStorage: { getItem: function () { return null; }, setItem: function () { }, removeItem: function () { } },
        alert: function () { }, setTimeout: function () { return 0; }, clearTimeout: function () { },
    };
    sandbox.window = sandbox;
    sandbox.globalThis = sandbox;
    vm.createContext(sandbox);

    const files = ['04-cards.js', '08-board-data.js', '15-board-actions.js', '20-jobset-core.js',
        '21-jobset-levels.js', '22-jobset-chain.js', '23-jobset-end.js', '24-jobset-fields.js',
        '27a-jobset-steps.js', '27b-jobset-stepcfg.js', '27c-jobset-chain-render.js', '27d-jobset-slots.js',
        '27e-jobset-hotkeys.js', '27f-jobset-export.js', '29-jobset-init.js', '42-jobset-batch.js',
        '43-jobset-cell-queue.js', '52-jobset-actions.js'];
    files.forEach(function (f) {
        try {
            vm.runInContext(fs.readFileSync(path.join(JS_DIR, f), 'utf8'), sandbox, { filename: f });
        } catch (e) {
            console.log('LOAD ' + f + ': ' + e.message);
        }
    });

    // ★ 2026-12-10：通用动作定义已搬进 JSON，24 里是空壳。
    //   测试是同步的，不等 fetch —— 直接把 JSON 内容喂给同步函数
    //   jobApplyGenericActions()（它不返回 Promise），三个数组就填好了。
    try {
        const genRaw = JSON.parse(fs.readFileSync(
            path.join(__dirname, '..', 'static', 'data', 'action', 'generic.json'), 'utf8'));
        vm.runInContext('jobApplyGenericActions(' + JSON.stringify(genRaw) + ')', sandbox);
    } catch (e) {
        console.log('LOAD generic.json: ' + e.message);
    }

    vm.runInContext(`
renderAllBoards = function(){};
updatePreview = function(){};
setStatus = function(m){ __status = m; };
jobRenderSeqChains = function(){};
jobRenderSlots = function(){};
jobFillForm = function(){};
jobRenderTabs = function(){};
jobRenderEndParams = function(){};
jobRenderMech = function(){};
jobRenderRefGhosts = function(){};
jobRenderPlantGrid = function(){};
jobRenderCurrentBoard = function(){};
jobOuterRefreshBadge = function(){};
jobRefreshBossLineupUI = function(){};
jobSaveCurrentBoard = function(){};
jobSaveLocal = function(){ __saves = (__saves||0) + 1; };
var __status = '', __saves = 0;
plantCache = [
  { name: '豌豆射手', img: 'a.png', rare: 0 },
  { name: '坚果墙',   img: 'b.png', rare: 0 },
  { name: '向日葵',   img: 'c.png', rare: 0 }
];
function blankBoard(){
  var b = [];
  for (var r = 0; r < 5; r++) { var row = []; for (var c = 0; c < 9; c++) row.push([]); b.push(row); }
  return b;
}
function plantItem(slot, name, r, c, mode, seq){
  return { id: 'card' + slot, label: name, type: 'plant', mode: mode || 'once',
           col: c + 1, row: r + 1, seq: seq || 1,
           plant: { name: name, img: null, rare: 0 } };
}
`, sandbox);
    return sandbox;
}

// ============================================================
// 1）存盘：不同 ms 的相邻同槽步骤不合并，各写各的 ms
// ============================================================
console.log('1. jobStepsToSegs：ms 不同 -> 不合并，各段带自己的 ms');
{
    const s = mkSandbox();
    const r = vm.runInContext(`
({
  same: jobStepsToSegs([
    { kind: 'plant', key: 'card1', gidx: 0, ms: 80 },
    { kind: 'plant', key: 'card1', gidx: 1, ms: 80 }
  ]),
  diff: jobStepsToSegs([
    { kind: 'plant', key: 'card1', gidx: 0, ms: 80 },
    { kind: 'plant', key: 'card1', gidx: 1, ms: 120 }
  ]),
  oneNoMs: jobStepsToSegs([
    { kind: 'plant', key: 'card1', gidx: 0, ms: 80 },
    { kind: 'plant', key: 'card1', gidx: 1 }
  ])
});
`, s);
    eq(r.same.length, 1, 'ms 相同 -> 合并成 1 段');
    eq(r.same[0].ms, 80, '合并后的段保留 ms');
    eq(r.diff.length, 2, 'ms 不同 -> 拆成 2 段（不能把其中一个时长吃掉）');
    eq(r.diff.map(function (x) { return x.ms; }), [80, 120], '两段分别带 80 / 120');
    eq(r.oneNoMs.length, 2, '一段有 ms、一段没有 -> 不合并');
    eq(r.oneNoMs[1].ms, undefined, '没有 ms 的那段保持未设置（走缺省）');
}

// ============================================================
// 2）读回：存盘 → 解析，每一步的 ms 都回得来
// ============================================================
console.log('2. 存盘 -> 读回：每步 ms 不丢');
{
    const s = mkSandbox();
    const r = vm.runInContext(`
jobTables.length = 0;
jobNewTable();
var t = jobTables[0];
currentTable = 0;
initBoards();
boardEarly[0][0].push(plantItem(1, '豌豆射手', 0, 0, 'once', 1));
boardEarly[0][2].push(plantItem(1, '豌豆射手', 0, 2, 'once', 2));
var steps = [
  { kind: 'plant', key: 'card1', gidx: 0, ms: 90 },
  { kind: 'plant', key: 'card1', gidx: 1, ms: 0 }
];
jobStoreSteps(t, 'once', boardEarly, steps);
var segs = t.slotOrder.map(function(x){ return { key: x.key, ms: x.ms }; });
var back = jobResolveSteps(t, 'once', boardEarly).map(function(x){ return x.ms; });
({ segs: segs, back: back });
`, s);
    eq(r.segs.length, 2, '两个不同的 ms -> 存成两段');
    eq(r.segs.map(function (x) { return x.ms; }), [90, 0], '段上分别写 90 / 0（0 = 瞬滑是合法值）');
    eq(r.back, [90, 0], '读回来的两步各自保留 90 / 0');
}

// ============================================================
// 3）导出：jobBuildChain 把段上的 ms 带给 agent
// ============================================================
console.log('3. 导出：段上的 ms 原样进 item.ms');
{
    const s = mkSandbox();
    const r = vm.runInContext(`
jobTables.length = 0;
jobNewTable();
var t = jobTables[0];
currentTable = 0;
initBoards();
boardEarly[0][0].push(plantItem(1, '豌豆射手', 0, 0, 'once', 1));
t.slotOrder = [{ key: 'card1', from: 0, to: 1, picked: [0], ms: 123 }];
var chain = jobBuildChain(t, boardEarly, 'once');
({ n: chain.length, ms: chain[0] && chain[0].ms, key: chain[0] && chain[0].key });
`, s);
    eq(r.n, 1, '导出 1 段');
    eq(r.ms, 123, 'item.ms = 123（不再只靠作业集级 swipeMs）');
    eq(r.key, 'card1', '还是原来的植物键');
}

// ============================================================
// 4）作业集级「总水阀」已删除：缺省固定 80ms，且绝不把空值当 0
//    ★ 2026-12-06 实库事故复盘：总水阀被设成 0 + 载入时「固化到每段」，
//      把一份作业集的 443 个种植段全写成 ms:0（瞬滑）。所以这里钉死：
//      · jobMigrateSwipeMs 必须**不存在**（不再往用户段里写缺省值）；
//      · 就算 jobMeta 里还残留 swipeMs，也不再被读；
//      · 空值（''/null）一律当「没设置」-> 80。
// ============================================================
console.log('4. 总水阀已删：缺省固定 80ms，空值绝不当 0');
{
    const s = mkSandbox();
    const r = vm.runInContext(`
var hasMigrate = (typeof jobMigrateSwipeMs);
jobMeta.swipeMs = 70;                        // 旧缓存残留的「总水阀」
var readMeta = jobGetSwipeMs();
var t = {
  slotOrder: [
    { key: 'card1', from: 0, to: 2, picked: [0, 1] },          // 旧段：没有 ms
    { key: 'feed',  from: 0, to: 1, picked: [0], ms: '' }       // 空串：当没设置
  ]
};
var segsIn = t.slotOrder.slice();
// 通用动作段不需要棋盘落点 -> 直接验证「读入」这一侧：''/缺失都不升级成 ms
var steps = jobSegsToSteps(boardEarly, [
  { key: 'ga:wait', ms: '' },
  { key: 'ga:wait', ms: 0 }
], 'once');
// 「写回」这一侧：''/null 不落盘，0 原样落盘
var segsOut = jobStepsToSegs([
  { kind: 'generic', key: 'ga:wait', ms: '' },
  { kind: 'generic', key: 'ga:wait', ms: null },
  { kind: 'generic', key: 'ga:wait', ms: 0 }
]);
({
  hasMigrate: hasMigrate,
  readMeta: readMeta,
  segAfter: t.slotOrder.map(function (x) { return x.ms; }),
  stepMs: steps.map(function (x) { return x.ms; }),
  outMs: segsOut.map(function (x) { return x.ms; })
});
`, s);
    eq(r.hasMigrate, 'undefined', 'jobMigrateSwipeMs 已删除（不再往用户段里写缺省值）');
    eq(r.readMeta, 80, '旧缓存残留 jobMeta.swipeMs=70 不再被读，缺省仍是 80');
    eq(r.segAfter, [undefined, ''], '载入不篡改段上的 ms（没写的仍是没写、空串原样）');
    eq(r.stepMs, [undefined, 0], '空串当没设置（不是 0）；显式的 0 原样保留');
    eq(r.outMs, [undefined, undefined, 0], '写回时空串/null 不落盘，只有显式 0 才写成 ms:0');
}

// ============================================================
// 5）⚙ 取值：这一步的 ms 优先，未设置才回落缺省
// ============================================================
console.log('5. jobStepSwipeMsOf：这一步优先，回落缺省（缺省 = 80ms）');
{
    const s = mkSandbox();
    const r = vm.runInContext(`
var defaultMs = jobGetSwipeMs();
jobMeta.swipeMs = 70;
({
  defaultMs: defaultMs,
  own: jobStepSwipeMsOf({ kind: 'plant', key: 'card1', gidx: 0, ms: 0 }),
  none: jobStepSwipeMsOf({ kind: 'plant', key: 'card1', gidx: 0 }),
  empty: jobStepSwipeMsOf({ kind: 'plant', key: 'card1', gidx: 0, ms: '' }),
  nullv: jobStepSwipeMsOf({ kind: 'plant', key: 'card1', gidx: 0, ms: null }),
  junk: jobStepSwipeMsOf({ kind: 'plant', key: 'card1', gidx: 0, ms: 'abc' }),
  noMax: jobStepSwipeMsOf({ ms: 99999 }),
  def: jobGetSwipeMs()
});
`, s);
    eq(r.defaultMs, 80, '缺省值是 80ms（常量，不读作业集）');
    eq(r.own, 0, '这一步写了 0（瞬滑）就返回 0，不回落缺省');
    eq(r.none, 80, '没设置 -> 回落缺省 80');
    eq(r.empty, 80, '空串当没设置 -> 80（不是 0）');
    eq(r.nullv, 80, 'null 当没设置 -> 80（不是 0）');
    eq(r.junk, 80, '非数字当没设置 -> 80');
    // ★ 2026-12-12 用户要求：「所有要填的都没有上限，下限为 0」。
    //   以前这里夹到 5000，于是块上写 6000ms、⚙ 弹窗显示 5000（第 3 条）。
    eq(r.noMax, 99999, '时长没有上限：99999 原样返回（不再夹到 5000）');
    eq(r.def, 80, '旧残留 swipeMs=70 不影响缺省');
}

// ============================================================
// 6）多选批量调参：连击对所有勾选步骤生效；滑动时长只给滑动步骤
// ============================================================
console.log('6. 批量调参：连击作用于所有勾选步骤，滑动时长只给滑动步骤');
{
    const s = mkSandbox();
    const r = vm.runInContext(`
jobTables.length = 0;
jobNewTable();
var t = jobTables[0];
currentTable = 0;
initBoards();
boardEarly[0][0].push(plantItem(1, '豌豆射手', 0, 0, 'once', 1));
boardEarly[0][2].push(plantItem(1, '豌豆射手', 0, 2, 'once', 2));
boardEarly[0][4].push(plantItem(2, '坚果墙',   0, 4, 'once', 1));
// 点击格子（没有滑动，批量只吃连击、不写 ms）
boardEarly[0][6].push({ id: 'tapcell', label: '点击格子', type: 'tapcell', mode: 'once',
                        col: 7, row: 1, seq: 1 });
var steps = jobResolveSteps(t, 'once', boardEarly);
jobSeqSel = {};
steps.forEach(function (st) {
  if (st.key === 'card1' || st.key === 'tapcell') jobSeqSel[jobPickId('once', st)] = true;
});
var bulk = jobBulkStepsList();
// 模拟「点工具栏按钮」后的上下文（真实入口是 jobOpenBulkParams）
_stepCfgCtx = { which: 'once', st: bulk[0].st, bulk: bulk };
var nMs = jobBulkSetField('ms', 0);
var nTimes = jobBulkSetField('times', 3);
var segs = (t.slotOrder || []).map(function (x) { return { key: x.key, ms: x.ms, times: x.times }; });
var back = jobResolveSteps(t, 'once', boardEarly).map(function (x) { return { key: x.key, ms: x.ms, times: x.times }; });
var stillPicked = jobSelectedCount('once');
({ bulkKeys: bulk.map(function (e) { return e.st.key; }), nMs: nMs, nTimes: nTimes,
   segs: segs, back: back, stillPicked: stillPicked });
`, s);
    eq(r.bulkKeys, ['card1', 'card1', 'tapcell'], '勾选里 3 步（等待没有参数，不在批量列表里）');
    eq(r.nMs, 2, '滑动时长只写回 2 个滑动步骤（点击格子跳过）');
    eq(r.nTimes, 3, '连击次数写回全部 3 步（含点击格子）');
    eq(r.segs.filter(function (x) { return x.key === 'card1'; }).map(function (x) { return x.ms; }),
        [0], '两步 card1 的 ms 都变成 0（0 = 瞬滑，合法值；同 ms 会合并成一段）');
    eq(r.segs.filter(function (x) { return x.key === 'card1'; }).map(function (x) { return x.times; }),
        [3], '连击次数 3 也写进同一段');
    eq(r.segs.filter(function (x) { return x.key === 'card2'; }).map(function (x) { return x.ms; }),
        [undefined], '没勾选的 card2 不受影响（仍是未设置）');
    eq(r.segs.filter(function (x) { return x.key === 'tapcell'; }).map(function (x) { return x.ms; }),
        [undefined], '点击格子没有滑动 -> 不写 ms');
    eq(r.segs.filter(function (x) { return x.key === 'tapcell'; }).map(function (x) { return x.times; }),
        [3], '点击格子的连击次数照样被批量改到');
    eq(r.stillPicked, 3, '批量改完勾选保留');
}

// ============================================================
// 7）批量改通用动作的参数后：勾选不丢（id 含参数，必须跟着迁移）
// ============================================================
console.log('7. 批量改通用动作参数：勾选跟着迁移，不会「改一下就全掉了」');
{
    const s = mkSandbox();
    const r = vm.runInContext(`
jobTables.length = 0;
jobNewTable();
var t = jobTables[0];
currentTable = 0;
initBoards();
boardEarly[0][0].push(plantItem(1, '豌豆射手', 0, 0, 'once', 1));
// 链条 = 一株植物 + 一个通用动作（点波）
t.slotOrder = [
  { key: 'card1', from: 0, to: 1, picked: [0] },
  { key: 'ga:wave', ga: 'wave', times: 1 }
];
var steps = jobResolveSteps(t, 'once', boardEarly);
jobSeqSel = {};
steps.forEach(function (st) {
  if (st.key === 'ga:wave' || st.key === 'card1') jobSeqSel[jobPickId('once', st)] = true;
});
var before = jobSelectedCount('once');
var bulk = jobBulkStepsList();
_stepCfgCtx = { which: 'once', st: bulk[0].st, bulk: bulk };
var n = jobBulkSetField('times', 4);
var after = jobSelectedCount('once');
var bulk2 = jobBulkStepsList();
({ before: before, n: n, after: after, bulk2: bulk2.length });
`, s);
    eq(r.before, 2, '改之前勾了 2 项（植物 + 点波）');
    eq(r.n, 2, '批量改连击次数写回 2 步');
    eq(r.after, 2, '改完之后勾选仍是 2 项（通用动作的 id 已迁移）');
    eq(r.bulk2, 2, '再次取批量列表仍是 2 步（可以接着调第二项参数）');
}

// ============================================================
// 8）批量弹窗渲染：连击三件套 + 滑动时长（有滑动步骤时才多一行）
// ============================================================
console.log('8. 批量弹窗渲染：4 行参数，改哪行都作用于勾选项');
{
    const s = mkSandbox();
    const r = vm.runInContext(`
jobTables.length = 0;
jobNewTable();
var t = jobTables[0];
currentTable = 0;
initBoards();
boardEarly[0][0].push(plantItem(1, '豌豆射手', 0, 0, 'once', 1));
var steps = jobResolveSteps(t, 'once', boardEarly);
jobSeqSel = {};
steps.forEach(function (st) { jobSeqSel[jobPickId('once', st)] = true; });
var bulk = jobBulkStepsList();
_stepCfgCtx = { which: 'once', st: bulk[0].st, bulk: bulk };
var box = document.createElement('div'); box.id = 'scParamsBody';
jobRenderStepCfgParams();
var labels = [], numInputs = 0, checks = 0;
(box.children || []).forEach(function (c) {
  if (c.className !== 'sc-row') return;
  (c.children || []).forEach(function (x) {
    if (x.className === 'sc-row-label') labels.push(x.textContent);
    if (x.tagName === 'input') {
      if (x.type === 'checkbox') checks++; else numInputs++;
    }
  });
});
({ labels: labels, numInputs: numInputs, checks: checks });
`, s);
    eq(r.labels, ['连击次数', '连击间隔', '连击参与识别', '滑动时长'], '渲染出 4 行（等待/点击类不会少行）');
    eq(r.numInputs, 3, '3 个数字框（连击次数 / 连击间隔 / 滑动时长）');
    eq(r.checks, 1, '1 个复选框（连击参与识别）');
}

// ============================================================
// 9）⚙ 回显：连击次数照实显示，**不许被夹到 20**
//
//   ★ 2026-12-11 用户实报：块上写着「喂豆 ×65」，点进 ⚙ → 调配参数，
//     输入框里却是 20。根因是三处 bindInt 的初值写成了
//     `Math.min(20, Math.max(1, Number(st.times) || 1))` ——
//     那个 20 是从「切换形态」JSON 的 max:20 抄来的**默认值**，被当成了上限，
//     于是 >20 的连击（喂豆 65、点波 30…）一律显示成 20。
//     更糟的是 bindInt 会把这个显示值当成输入框的值，用户随手改一下别的行
//     触发 change 时，20 就被写回数据 —— 显示错了还会把数据改错。
//   口径：输入框 min=1 / max=9999（与 agent 端 GENERIC_FORM_TIMES_MAX 一致），
//        初值只按这个区间夹，不引入任何别的魔数。
// ============================================================
console.log('9. ⚙ 回显：连击次数照实显示（喂豆 ×65 就是 65，不是 20）');
{
    const s = mkSandbox();
    const r = vm.runInContext(`
jobTables.length = 0;
jobNewTable();
var t = jobTables[0];
currentTable = 0;
initBoards();
boardEarly[0][0].push(plantItem(1, '豌豆射手', 0, 0, 'once', 1));
// 喂豆落子（棋盘上要有标记，段才会解析出步骤）
boardEarly[0][0].push({ id: 'feed', label: '喂豆', type: 'feed', mode: 'once',
                        col: 1, row: 1, seq: 1 });
// 喂豆一步，连击 65（用户实际那份作业集就是这个数）
t.slotOrder = [{ key: 'feed', from: 0, to: 1, picked: [0], times: 65 }];
var steps = jobResolveSteps(t, 'once', boardEarly);
var feedSt = steps.filter(function (x) { return x.key === 'feed'; })[0];

// ① 滑动类（喂豆）：直接渲染 ⚙ 的二级内容，读「连击次数」输入框的值
var box = document.createElement('div'); box.id = 'scParamsBody';
_stepCfgCtx = { which: 'once', st: feedSt };
jobRenderStepCfgParams();
var shown = {};
(box.children || []).forEach(function (c) {
  if (c.className !== 'sc-row') return;
  var lb = '', inp = null;
  (c.children || []).forEach(function (x) {
    if (x.className === 'sc-row-label') lb = x.textContent;
    if (x.tagName === 'input') inp = x;
  });
  if (lb && inp) shown[lb] = { value: inp.value, min: inp.min, max: inp.max };
});

// ② 其它两个也走同一段夹取的分支：切换形态 / 自定义动作
function firstInputOf(st) {
  var b = document.createElement('div'); b.id = 'scParamsBody';
  _stepCfgCtx = { which: 'once', st: st };
  jobRenderStepCfgParams();
  var out = [];
  (b.children || []).forEach(function (c) {
    if (c.className !== 'sc-row') return;
    (c.children || []).forEach(function (x) { if (x.tagName === 'input') out.push(x); });
  });
  return out;
}
var formInps = firstInputOf({ kind: 'generic', key: 'ga:form', slot: 1, times: 65 });
var customInps = firstInputOf({ kind: 'generic', key: 'ga:custom', act: 'click',
                                from: '下一波', times: 65 });

// ③ 批量模式也照实显示（它本来就是 9999 那档，钉死别再退回去）
jobSeqSel = {};
steps.forEach(function (st) { jobSeqSel[jobPickId('once', st)] = true; });
var bulk = jobBulkStepsList();
_stepCfgCtx = { which: 'once', st: bulk[0].st, bulk: bulk };
var bbox = document.createElement('div'); bbox.id = 'scParamsBody';
jobRenderStepCfgParams();
var bulkFirst = null;
(bbox.children || []).forEach(function (c) {
  if (bulkFirst || c.className !== 'sc-row') return;
  (c.children || []).forEach(function (x) { if (x.tagName === 'input' && !bulkFirst) bulkFirst = x; });
});

({
  feedTimes: shown['连击次数'] && shown['连击次数'].value,
  feedMax: shown['连击次数'] && shown['连击次数'].max,
  formTimes: formInps[1] && formInps[1].value,
  customTimes: customInps[0] && customInps[0].value,
  bulkTimes: bulkFirst && bulkFirst.value
});
`, s);
    eq(r.feedTimes, 65, '喂豆 ×65 的 ⚙ 回显是 65（不是 20）');
    eq(r.feedMax, '9999', '输入框上限仍是 9999（与 agent 端一致）');
    eq(r.formTimes, 65, '切换形态的次数回显也是 65（不被 JSON 的 max:20 带偏）');
    eq(r.customTimes, 65, '自定义动作的连击回显也是 65');
    eq(r.bulkTimes, 65, '批量模式回显 65（一直是 9999 那档，别退回去）');
}

// ============================================================
// 10）块上标签 ↔ ⚙ 弹窗：同一个数，不许一个显示 65 一个显示 20
//    ★ 切换形态的「次数」走 JSON 的 params.max 做夹取（jobParamValue），
//      以前 JSON 写的是 max:20、agent 端却是 9999 —— 于是块上写「20次」、
//      真实数据 65。这里钉死：JSON 的上限必须与 JOB_TIMES_MAX / agent 一致。
// ============================================================
console.log('10. 块上标签与弹窗同一个口径（切换形态次数）');
{
    const s = mkSandbox();
    const r = vm.runInContext(`
var ga = jobGenericActionById('form');
var p = jobActionParams(ga).filter(function (x) { return x.key === 'times'; })[0];
({
  jsonMax: p.max,
  jobTimesMax: JOB_TIMES_MAX,
  chip: jobParamsSummary(ga, { key: 'ga:form', slot: 1, times: 65 }),
  value: jobParamValue({ key: 'ga:form', slot: 1, times: 65 }, p),
  chipDefault: jobParamsSummary(ga, { key: 'ga:form', slot: 1 })
});
`, s);
    eq(r.jobTimesMax, 9999, '编辑器连击上限常量 = 9999');
    eq(r.jsonMax, r.jobTimesMax, '切换形态 JSON 的 times.max 与编辑器常量一致（都 9999）');
    eq(r.value, 65, '段上 times=65 读出来就是 65（不再被 max:20 夹成 20）');
    eq(r.chip, '槽1 丨 65次', '块上标签写 65次（与弹窗同一个数）');
    eq(r.chipDefault, '槽1 丨 1次', '没设次数时仍显示缺省 1次');
}

console.log(fails ? ('\n❌ 有 ' + fails + ' 条断言失败') : '\n✅ 全部通过（滑动时长每步独立）');
process.exit(fails ? 1 : 0);

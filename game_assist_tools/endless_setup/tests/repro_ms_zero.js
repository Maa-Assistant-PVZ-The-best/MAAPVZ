// ============================================================
// 回归测试：0 与「没填」必须分得开（2026-12-12）
//
// 治的是 HANDOFF_前端同类bug排查_2026-12-11.md 里那 8 条，
// 它们是同一个病的三个变种：
//
//  A. 「0」被当成「没设置」 —— 第 1、2、7 条
//     · 自定义动作 ms=0（瞬滑）在 ⚙ 里显示成 600，而且一点别处就写回 600（会改坏数据）；
//     · 等待 ms=0 块上写 0、弹窗写 1000（块上在骗人：运行时 0 会被当成 1 秒）。
//
//  B. 「没填」被当成「填了 0」 —— 第 8 条
//     · 收尾参数清空输入框 = 恢复默认；以前被写成 0（收尾前等待消失 / 变成立刻收尾）。
//
//  C. 显示端各写一份上限 —— 第 3、4、5、6 条
//     · 滑动 6000 块上显示、弹窗夹成 5000；comboMs/slot/cps/waveMs 一打开就被改小；
//     · 批量调参三步不同时显示缺省 80（不是任何一步的真实值）。
//   用户口径（2026-12-12）：「所有要填的都没有上限，下限为 0」。
//     → 前端不再夹上限；0 是合法值，只有 undefined / null / '' 才是「没设置」。
//     → 等待是唯一保留下限 1 的时长（agent 端 _dsl_seconds 把 <=0 当 1 秒）。
//
// 运行：node tests\repro_ms_zero.js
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
            createTextNode: function (t) { return { textContent: String(t), nodeValue: String(t) }; },
            head: { appendChild: function () { } },
        },
        localStorage: { getItem: function () { return null; }, setItem: function () { }, removeItem: function () { } },
        alert: function () { }, setTimeout: function () { return 0; }, clearTimeout: function () { },
    };
    sandbox.window = sandbox;
    sandbox.globalThis = sandbox;
    vm.createContext(sandbox);

    // ★ 33-jobset-custom.js 是第 1/7 条的主体，必须加载
    const files = ['04-cards.js', '08-board-data.js', '15-board-actions.js', '20-jobset-core.js',
        '21-jobset-levels.js', '22-jobset-chain.js', '23-jobset-end.js', '24-jobset-fields.js',
        '27a-jobset-steps.js', '27b-jobset-stepcfg.js', '27c-jobset-chain-render.js', '27d-jobset-slots.js',
        '27e-jobset-hotkeys.js', '27f-jobset-export.js', '29-jobset-init.js', '33-jobset-custom.js',
        '42-jobset-batch.js', '43-jobset-cell-queue.js', '52-jobset-actions.js'];
    files.forEach(function (f) {
        try {
            vm.runInContext(fs.readFileSync(path.join(JS_DIR, f), 'utf8'), sandbox, { filename: f });
        } catch (e) {
            console.log('LOAD ' + f + ': ' + e.message);
        }
    });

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
jobRenderCustomTarget = function(){};
jobRenderCustomTypes = function(){};
var __status = '', __saves = 0;
_jobCoordsCache = { '下一波': [1, 2], '格子1_1': [3, 4], '格子1_2': [5, 6] };
plantCache = [
  { name: '豌豆射手', img: 'a.png', rare: 0 },
  { name: '坚果墙',   img: 'b.png', rare: 0 }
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

// 从一段容器里按「行标签」取出数字输入框（假 DOM：直接走 children）
const GRAB = `
function grabRows(box){
  var out = {};
  (box.children || []).forEach(function (c) {
    if (c.className !== 'sc-row' && c.className !== 'sc-row ') return;
  });
  return out;
}
`;

// ============================================================
// 1）第 1 条：自定义动作 ms=0 在 ⚙ 内嵌编辑器里显示 0（不是 600/800/300）
// ============================================================
console.log('1. 第 1 条：自定义动作 ms=0（瞬滑）在 ⚙ 里就是 0');
{
    const s = mkSandbox();
    const r = vm.runInContext(`
function msInpOf(st){
  var host = document.createElement('div');
  jobRenderCustomCfgInto(host, st, function(){});
  // 内嵌编辑器：类型按钮行 + fields；fields 里有 msRow（input.cp 无 class，靠 type=number 找）
  var found = null;
  function walk(el){
    (el.children || []).forEach(function (c){
      if (!found && c.tagName === 'input' && c.type === 'number') found = c;
      walk(c);
    });
  }
  walk(host);
  return found;
}
var swipe0 = msInpOf({ key: 'ga:custom', ga: 'custom', act: 'swipe',
                       from: '下一波', to: '格子1_1', ms: 0 });
var hold0  = msInpOf({ key: 'ga:custom', ga: 'custom', act: 'hold', from: '下一波', ms: 0 });
var multi0 = msInpOf({ key: 'ga:custom', ga: 'custom', act: 'multi', ms: 0,
                       pairs: [['下一波','格子1_1'], ['下一波','格子1_2']] });
var swipeNo = msInpOf({ key: 'ga:custom', ga: 'custom', act: 'swipe',
                        from: '下一波', to: '格子1_1' });
var swipeBig = msInpOf({ key: 'ga:custom', ga: 'custom', act: 'swipe',
                         from: '下一波', to: '格子1_1', ms: 999999 });
({
  swipe0: swipe0 && swipe0.value, swipe0Max: swipe0 && swipe0.max,
  hold0: hold0 && hold0.value,
  multi0: multi0 && multi0.value,
  swipeNo: swipeNo && swipeNo.value,
  swipeBig: swipeBig && swipeBig.value, swipeBigMax: swipeBig && swipeBig.max
});
`, s);
    eq(r.swipe0, '0', '滑动 ms=0 显示 0（不是 600）');
    eq(r.hold0, '0', '长按 ms=0 显示 0（不是 800）');
    eq(r.multi0, '0', '多指 ms=0 显示 0（不是 300）');
    eq(r.swipeNo, '600', '没设置 ms -> 回落缺省 600（缺省值本身没坏）');
    eq(r.swipeBig, '999999', '时长没有上限：999999 原样显示');
    eq(r.swipeBigMax, undefined, '内嵌编辑器的时长框不再设 max（与独立弹窗同一个口径）');
}

// ============================================================
// 2）第 1 条（写回）+ 第 7 条：点一下别的控件，0 不许被写成 600
//    —— 这是「显示错」升级成「数据被改坏」的那一步
// ============================================================
console.log('2. 第 1/7 条：写回路径不许把 0 变成缺省值');
{
    const s = mkSandbox();
    const r = vm.runInContext(`
var patched = [];
function grabField(host){
  // 内嵌编辑器的 fields 容器：第一个 div 带 typeBar，第二个是 fields
  return host.children.filter(function (c) { return c.tagName === 'div'; });
}
function emitAfterRender(st, act){
  var got = null;
  var host = document.createElement('div');
  jobRenderCustomCfgInto(host, st, function (p) { got = p; });
  // 模拟「用户什么都没改，只是点了下类型按钮」——按钮 click 会 renderFields + emit
  function findBtn(el, label){
    var hit = null;
    (el.children || []).forEach(function (c){
      if (!hit && c.tagName === 'button' && c.textContent === label) hit = c;
      if (!hit) hit = findBtn(c, label);
    });
    return hit;
  }
  var b = findBtn(host, act);
  if (b) b.dispatchEvent({ type: 'click' });
  return got;
}
var sw = emitAfterRender({ key: 'ga:custom', ga: 'custom', act: 'swipe',
                           from: '下一波', to: '格子1_1', ms: 0 }, '滑动');
var ho = emitAfterRender({ key: 'ga:custom', ga: 'custom', act: 'hold',
                           from: '下一波', ms: 0 }, '长按');
var no = emitAfterRender({ key: 'ga:custom', ga: 'custom', act: 'swipe',
                           from: '下一波', to: '格子1_1' }, '滑动');
({ sw: sw && sw.ms, ho: ho && ho.ms, no: no && no.ms });
`, s);
    eq(r.sw, 0, '滑动 ms=0 时改别的字段，写回的仍是 0（不是 600）');
    eq(r.ho, 0, '长按 ms=0 时改别的字段，写回的仍是 0（不是 800）');
    eq(r.no, 600, '真·没设置才回落 600');
}

// ============================================================
// 3）第 7 条：插入路径 _cpBuildSeg 不许吃掉 0
// ============================================================
console.log('3. 第 7 条：「更多 → 自定义动作」插入时 0 不被换成缺省');
{
    const s = mkSandbox();
    const r = vm.runInContext(`
function build(act, extra){
  var box = document.createElement('div'); box.id = 'cpFields';
  jobCustomAct = act;
  _cpFingerCount = 2;
  jobRenderCustomFields();
  Object.keys(extra || {}).forEach(function (role) { box._rows.forEach(function (x){ if (x.role === role) x.row._inp.value = String(extra[role]); }); });
  return _cpBuildSeg();
}
function setMs(seg, val){ return seg; }
// 先按真实路径渲染，再把 ms 输入框改成 0（模拟用户清成 0）
function buildWithMs(act, msVal){
  var box = document.createElement('div'); box.id = 'cpFields';
  jobCustomAct = act;
  _cpFingerCount = 2;
  jobRenderCustomFields();
  // 坐标下拉框必须选上，否则 _cpBuildSeg 会以「缺坐标」返回 null（与 ms 无关）
  box._rows.forEach(function (x) {
    if (x.row._sel && !x.row._sel.value) x.row._sel.value = '下一波';
  });
  var row = box._rows.filter(function (x) { return x.role === 'ms'; })[0];
  if (row) row.row._inp.value = String(msVal);
  return _cpBuildSeg();
}
({
  swipe0: buildWithMs('swipe', 0),
  hold0: buildWithMs('hold', 0),
  multi0: buildWithMs('multi', 0),
  swipeEmpty: buildWithMs('swipe', ''),
  swipeDef: buildWithMs('swipe', 600)
});
`, s);
    eq(r.swipe0 && r.swipe0.ms, 0, '滑动插入时 ms=0 保持 0');
    eq(r.hold0 && r.hold0.ms, 0, '长按插入时 ms=0 保持 0');
    eq(r.multi0 && r.multi0.ms, 0, '多指插入时 ms=0 保持 0');
    eq(r.swipeEmpty && r.swipeEmpty.ms, 600, '清空输入框 -> 回落缺省 600（没填不是 0）');
    eq(r.swipeDef && r.swipeDef.ms, 600, '填 600 就是 600');
}

// ============================================================
// 4）第 2 条：等待 ms —— 块上内联框与 ⚙ 弹窗同一个口径
// ============================================================
console.log('4. 第 2 条：等待 ms 块上 = 弹窗（0/负数不再只出现在块上）');
{
    const s = mkSandbox();
    const r = vm.runInContext(`
function waitPanelVal(st){
  var box = document.createElement('div'); box.id = 'scParamsBody';
  _stepCfgCtx = { which: 'once', st: st };
  jobRenderStepCfgParams();
  var found = null;
  (box.children || []).forEach(function (c){
    if (c.className !== 'sc-row') return;
    (c.children || []).forEach(function (x){ if (x.tagName === 'input' && !found) found = x; });
  });
  return found;
}
function blockVal(st){
  jobTables.length = 0;
  jobNewTable();
  var t = jobTables[0];
  currentTable = 0;
  initBoards();
  t.slotOrder = [ st ];
  var steps = jobResolveSteps(t, 'once', boardEarly);
  var wrap = jobBuildGenericBlock(t, boardEarly, steps[0], 'once', 0, steps);
  var found = null;
  function walk(el){
    (el.children || []).forEach(function (c){
      if (!found && c.tagName === 'input') found = c;
      walk(c);
    });
  }
  walk(wrap);
  return found;
}
function both(ms){
  var st = { kind: 'wait', key: 'ga:wait', ms: ms };
  var p = waitPanelVal(st);
  var b = blockVal({ kind: 'wait', key: 'ga:wait', ms: ms });
  return { panel: p && String(p.value), panelMin: p && p.min,
           block: b && String(b.value), blockMin: b && b.min };
}
({ zero: both(0), neg: both(-3), none: both(undefined),
   k: both(1000), big: both(700000) });
`, s);
    eq(r.zero.panel, '1', '等待 ms=0：弹窗显示 1（0 会被运行时当成 1 秒，不能装作 0）');
    eq(r.zero.block, '1', '等待 ms=0：块上也是 1 —— 与弹窗同一个数');
    // 负数只可能来自手改 JSON：按「没设置」处理 -> 两边都显示缺省 1000。
    //   ★ 关键是**两边一样**：以前块上显示 -3、弹窗显示 1000。
    eq(r.neg.panel, '1000', '等待 ms=-3：弹窗显示缺省 1000（负数当没设置）');
    eq(r.neg.block, '1000', '等待 ms=-3：块上也显示 1000，不再显示 -3');
    eq(r.none.block, '1000', '没设置 -> 块上显示缺省 1000');
    eq(r.none.panel, '1000', '没设置 -> 弹窗也显示 1000');
    eq(r.k.block, '1000', 'ms=1000 两边都显示 1000');
    eq(r.big.block, '700000', '等待没有上限：700000 两边都照实显示');
    eq(r.zero.blockMin, '1', '块上输入框 min=1（0 是非法等待）');
}

// ============================================================
// 5）第 8 条：收尾参数清空 = 恢复默认（不是 0）
// ============================================================
console.log('5. 第 8 条：清空收尾输入框 = 恢复默认，不是写 0');
{
    const s = mkSandbox();
    const r = vm.runInContext(`
jobTables.length = 0;
jobNewTable();
var t = jobTables[0];
currentTable = 0;

function setInput(id, val){
  var el = document.getElementById(id);
  if (!el) { el = document.createElement('input'); el.id = id; }
  el.value = val;
  return el;
}
function type(which, v){
  setInput({post:'earlyEndPostDelay', loops:'earlyEndLoopCount', settle:'earlyEndSettleMs'}[which], v);
  jobOnEndParamInput(which);
}
var out = {};
[['post', ''], ['loops', ''], ['settle', '']].forEach(function (p) {
  t.endPostDelay = 999; t.endLoopCount = 999; t.endSettleMs = 999;
  type(p[0], p[1]);
  out['empty_' + p[0]] = [t.endPostDelay, t.endLoopCount, t.endSettleMs];
});
[[ 'post', 'abc'], ['loops', 'abc'], ['settle', 'abc']].forEach(function (p) {
  t.endPostDelay = 999; t.endLoopCount = 999; t.endSettleMs = 999;
  type(p[0], p[1]);
  out['junk_' + p[0]] = [t.endPostDelay, t.endLoopCount, t.endSettleMs];
});
// 显式 0 仍然算 0（0 圈 = 立刻收尾，是有语义的）
t.endPostDelay = 999; t.endLoopCount = 999; t.endSettleMs = 999;
type('loops', '0');
out.zero_loops = t.endLoopCount;
// 正常数字原样
t.endLoopCount = 999;
type('loops', '5');
out.n5_loops = t.endLoopCount;

// 读这一侧：jobEndParams 对 '' / 缺字段 / 0 的三种写法
out.read_empty = jobEndParams({ endPostDelay: '', endSettleMs: '', endLoopCount: '' });
out.read_missing = jobEndParams({});
out.read_zero = jobEndParams({ endPostDelay: 0, endSettleMs: 0, endLoopCount: 0 });
out.boss_zero = jobEndParams({ endSettleMs: 12345, bossEndSettleMs: 0 }, true);
out.boss_inherit = jobEndParams({ endSettleMs: 12345, bossEndSettleMs: '' }, true);
// 清空时把框回填成默认值，让用户看得见
setInput('earlyEndPostDelay', '');
jobOnEndParamInput('post');
out.refill = (document.getElementById('earlyEndPostDelay') || {}).value;
({ ...out });
`, s);
    eq(r.empty_post && r.empty_post[0], 15000, '清空「收尾前等待」-> 15000（不是 0）');
    eq(r.empty_loops && r.empty_loops[1], 3, '清空「循环链跑几圈」-> 3（不是 0 = 立刻收尾）');
    // 模型：GPT-6，思考强度：未知
    eq(r.empty_settle && r.empty_settle[2], 60000, '清空「等待结算时长」恢复 60 秒');
    eq(r.junk_post && r.junk_post[0], 15000, '输入 abc 仍回落 15000（两种「没填」现在同一套规矩）');
    eq(r.zero_loops, 0, '显式 0 圈仍算 0（立刻收尾是有语义的）');
    eq(r.n5_loops, 5, '输入 5 就是 5');
    eq(r.refill, '15000', '清空后输入框回填成默认值（用户看得见，不会「看不出问题」）');
    eq(r.read_empty.post, 15000, 'jobEndParams 读空串 -> 15000');
    eq(r.read_empty.settleMs, 60000, '等待结算留空时默认 60 秒');
    eq(r.read_missing.settleMs, 60000, '缺少等待结算字段时默认 60 秒');
    eq(r.read_zero.settleMs, 0, '显式等待结算 0 毫秒仍生效');
    eq(r.read_empty.loopN, 3, 'jobEndParams 读空串 -> 3 圈');
    eq(r.read_missing.post, 15000, 'jobEndParams 读缺字段 -> 15000');
    eq(r.read_zero.post, 0, 'jobEndParams 读显式 0 -> 0（合法的「不等」）');
    eq(r.read_zero.loopN, 0, 'jobEndParams 读显式 0 圈 -> 0');
    eq(r.boss_zero.settleMs, 0, 'Boss 显式等待 0 ms，保留独立配置');
    eq(r.boss_inherit.settleMs, 12345, 'Boss 等待时长留空时沿用普通关');
}

// ============================================================
// 6）第 3/5/6 条：显示端不再夹上限
// ============================================================
console.log('6. 第 3/5/6 条：不再有「显示端上限」（块上写多少，弹窗就显示多少）');
{
    const s = mkSandbox();
    const r = vm.runInContext(`
// ① 第 3 条：滑动 6000
var swipe6000 = jobStepSwipeMsOf({ kind: 'plant', key: 'card1', ms: 6000 });

// ② 第 5 条：槽位 99 / 连击间隔 20000
function panelInputs(st, pick){
  var box = document.createElement('div'); box.id = 'scParamsBody';
  _stepCfgCtx = { which: 'once', st: st };
  jobRenderStepCfgParams();
  var rows = {};
  (box.children || []).forEach(function (c){
    if (c.className !== 'sc-row') return;
    var lb = '', inp = null;
    (c.children || []).forEach(function (x){
      if (x.className === 'sc-row-label') lb = x.textContent;
      if (x.tagName === 'input') inp = x;
    });
    if (lb && inp) rows[lb] = { value: inp.value, max: inp.max };
  });
  return rows;
}
var formRows = panelInputs({ kind: 'generic', key: 'ga:form', slot: 99, times: 2, comboMs: 20000 }, null);
var custRows = panelInputs({ kind: 'generic', key: 'ga:custom', act: 'click', from: '下一波',
                             times: 1, comboMs: 20000 }, null);

// ③ 第 6 条：定时点波 cps=500 / waveMs=900000
var waveRows = panelInputs({ kind: 'generic', key: 'ga:timed_wave', cps: 500, waveMs: 900000 }, null);

// ④ JSON 参数声明里也不再有上限
var wga = jobGenericActionById('timed_wave');
var cpsP = jobActionParams(wga).filter(function (p) { return p.key === 'cps'; })[0];
var formGa = jobGenericActionById('form');
var slotP = jobActionParams(formGa).filter(function (p) { return p.key === 'slot'; })[0];
({
  swipe6000: swipe6000,
  formSlot: formRows['槽位'] && formRows['槽位'].value,
  formSlotMax: formRows['槽位'] && formRows['槽位'].max,
  formCombo: formRows['连击间隔'] && formRows['连击间隔'].value,
  custCombo: custRows['连击间隔'] && custRows['连击间隔'].value,
  cps: waveRows['目标频率'] && waveRows['目标频率'].value,
  waveMs: waveRows['点波时长'] && waveRows['点波时长'].value,
  cpsMax: cpsP && cpsP.max,
  slotMax: slotP && slotP.max,
  cpsVal: jobParamValue({ cps: 500 }, cpsP),
  slotVal: jobParamValue({ slot: 99 }, slotP)
});
`, s);
    eq(r.swipe6000, 6000, '滑动 6000 不再被夹成 5000（块上与弹窗同口径）');
    eq(r.formSlot, 99, '槽位 99 照实显示（不再一打开就变 8）');
    eq(r.formSlotMax, undefined, '槽位输入框不再声明 max 属性（无上限）');
    eq(r.formCombo, 20000, '连击间隔 20000 照实显示（不再夹 10000）');
    eq(r.custCombo, 20000, '自定义动作的连击间隔同样照实显示');
    eq(r.cps, 500, '定时点波 cps=500 照实显示（不再夹 100）');
    eq(r.waveMs, 900000, '定时点波 waveMs=900000 照实显示（不再夹 600000）');
    eq(r.cpsMax, undefined, 'generic.json 的 cps 不再声明 max');
    eq(r.slotMax, undefined, 'generic.json 的 slot 不再声明 max（越界由 agent 判无效）');
    eq(r.cpsVal, 500, 'jobParamValue 读 cps=500 就是 500（打开弹窗不再改数据）');
    eq(r.slotVal, 99, 'jobParamValue 读 slot=99 就是 99');
}

// ============================================================
// 7）第 4 条：批量调参各步不同时，不拿缺省 80 冒充真实值
// ============================================================
console.log('7. 第 4 条：批量滑动时长各步不同 -> 框里空着，不显示 80');
{
    const s = mkSandbox();
    const r = vm.runInContext(`
jobTables.length = 0;
jobNewTable();
var t = jobTables[0];
currentTable = 0;
initBoards();
// 三步同槽不同 ms（100 / 200 / 300）
boardEarly[0][0].push(plantItem(1, '豌豆射手', 0, 0, 'once', 1));
boardEarly[0][2].push(plantItem(1, '豌豆射手', 0, 2, 'once', 2));
boardEarly[0][4].push(plantItem(1, '豌豆射手', 0, 4, 'once', 3));
t.slotOrder = [
  { key: 'card1', from: 0, to: 1, picked: [0], ms: 100 },
  { key: 'card1', from: 1, to: 2, picked: [1], ms: 200 },
  { key: 'card1', from: 2, to: 3, picked: [2], ms: 300 }
];
var steps = jobResolveSteps(t, 'once', boardEarly);
jobSeqSel = {};
steps.forEach(function (st) { jobSeqSel[jobPickId('once', st)] = true; });
var bulk = jobBulkStepsList();
_stepCfgCtx = { which: 'once', st: bulk[0].st, bulk: bulk };

function bulkMs(){
  var box = document.createElement('div'); box.id = 'scParamsBody';
  jobRenderStepCfgParams();
  var found = null, tips = [];
  (box.children || []).forEach(function (c){
    if (c.className === 'sc-tip') tips.push(c.textContent);
    if (c.className !== 'sc-row') return;
    var lb = '', inp = null;
    (c.children || []).forEach(function (x){
      if (x.className === 'sc-row-label') lb = x.textContent;
      if (x.tagName === 'input') inp = x;
    });
    if (lb === '滑动时长') found = inp;
  });
  return { value: found && found.value, ph: found && found.placeholder, min: found && found.min, tips: tips };
}
var diff = bulkMs();
// 各步相同：照实显示那个共同值
//   ★ 必须重新取 bulk —— _stepCfgCtx.st 是**已解析的步骤快照**，改了 t.slotOrder
//     之后旧快照里的 ms 还是老值（真实界面里每次渲染前都会重新 jobBulkStepsList）。
t.slotOrder.forEach(function (x) { x.ms = 150; });
var bulk2 = jobBulkStepsList();
_stepCfgCtx = { which: 'once', st: bulk2[0].st, bulk: bulk2 };
var same = bulkMs();
({ diffValue: diff.value, diffPh: diff.ph, diffMin: diff.min, diffTips: diff.tips,
   sameValue: same.value, samePh: same.ph });
`, s);
    eq(r.diffValue, '', '三步 100/200/300 时框里是空的（不是缺省 80）');
    eq(r.diffPh, '不同（100 / 200 / 300）', 'placeholder 写清三步各自的真实值');
    ok(r.diffTips.some(function (t) { return t.indexOf('100 / 200 / 300') !== -1; }),
        '提示语写出真实值（不再是「按第一步显示」这种和代码不符的话）');
    eq(r.sameValue, 150, '三步相同 -> 照实显示共同值 150');
    eq(r.samePh, undefined, '三步相同时不需要 placeholder');
}

// ============================================================
// 8）捡豆：5 指滑动时长可调（2026-12-12 用户要求）
//
//   以前「捡豆」内部那 5 根手指的滑动时长**写死在后端**
//   （dsl.py 的 GENERIC_BEAN_MS = 100），前端既看不到也改不了 ——
//   用户原话：「我看了一下多指滑动没法调滑动速度」。
//   现在：段上存 ms，⚙ 里能调，缺省 300ms。
// ============================================================
console.log('8. 捡豆：5 指滑动时长能调，缺省 300ms');
{
    const s = mkSandbox();
    const r = vm.runInContext(`
function beanRows(st){
  var box = document.createElement('div'); box.id = 'scParamsBody';
  _stepCfgCtx = { which: 'once', st: st };
  jobRenderStepCfgParams();
  var rows = {};
  (box.children || []).forEach(function (c){
    if (c.className !== 'sc-row') return;
    var lb = '', inp = null;
    (c.children || []).forEach(function (x){
      if (x.className === 'sc-row-label') lb = x.textContent;
      if (x.tagName === 'input') inp = x;
    });
    if (lb && inp) rows[lb] = { value: inp.value, min: inp.min, max: inp.max };
  });
  return rows;
}
var none = beanRows({ kind: 'generic', key: 'ga:bean' });
var own  = beanRows({ kind: 'generic', key: 'ga:bean', ms: 450 });
var zero = beanRows({ kind: 'generic', key: 'ga:bean', ms: 0 });
var kind = jobStepCfgKind({ kind: 'generic', key: 'ga:bean' });

// 写回：改滑动时长 -> 段上真的落 ms
jobTables.length = 0;
jobNewTable();
var t = jobTables[0];
currentTable = 0;
initBoards();
t.slotOrder = [{ key: 'ga:bean', ga: 'bean' }];
var steps = jobResolveSteps(t, 'once', boardEarly);
var beanSt = steps[0];
_stepCfgCtx = { which: 'once', st: beanSt };
jobStepCfgSave({ ms: 450 });
var seg = (t.slotOrder || [])[0];

({ kind: kind,
   defVal: none['滑动时长'] && none['滑动时长'].value,
   defMin: none['滑动时长'] && none['滑动时长'].min,
   defMax: none['滑动时长'] && none['滑动时长'].max,
   ownVal: own['滑动时长'] && own['滑动时长'].value,
   zeroVal: zero['滑动时长'] && zero['滑动时长'].value,
   hasTimes: !!none['连击次数'],
   segMs: seg && seg.ms,
   jsonDef: (function(){ var p = jobActionParams(jobGenericActionById('bean'))
                          .filter(function(x){return x.key==='ms';})[0];
                        return p && p.def; })(),
   beanDefaultConst: JOB_BEAN_MS_DEFAULT,
   // ★ 插入路径：新插入的捡豆段必须**显式带 ms=300**。
   //   否则运行时无法区分「新段想用 300」和「老段根本没有这个参数（该按 100 跑）」。
   insertPatch: jobDefParamsPatch(jobGenericActionById('bean')),
   wavePatch: jobDefParamsPatch(jobGenericActionById('wave')) });
`, s);
    eq(r.kind, 'bean', '捡豆有自己的一档（不再是 clickish 的「点击没有滑动时长」）');
    eq(r.defVal, 300, '没设过 -> 滑动时长显示缺省 300');
    eq(r.jsonDef, 300, 'generic.json 里捡豆 ms 的 def 也是 300');
    eq(r.beanDefaultConst, 300, '编辑器常量 JOB_BEAN_MS_DEFAULT = 300');
    eq(r.defMin, '0', '下限 0（允许瞬滑）');
    eq(r.defMax, undefined, '无上限');
    eq(r.ownVal, 450, '段上写了 450 -> 显示 450');
    eq(r.zeroVal, 0, '段上是 0（瞬滑）-> 显示 0，不被当成没设置');
    eq(r.hasTimes, true, '捡豆仍然可以调连击次数');
    eq(r.segMs, 450, '改滑动时长 -> 真的写回段上的 ms');
    eq(r.insertPatch, { ms: 300 }, '新插入的捡豆段显式带 ms=300（老段不带 -> 后端仍按 100）');
    eq(r.wavePatch, {}, '没有参数的动作（点波）不会被塞多余字段');
}

console.log(fails ? ('\n❌ 有 ' + fails + ' 条断言失败') : '\n✅ 全部通过（0 与「没填」已分开）');
process.exit(fails ? 1 : 0);

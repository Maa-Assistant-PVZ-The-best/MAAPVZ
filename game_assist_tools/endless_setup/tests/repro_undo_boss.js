// ============================================================
// 回归测试：撤销与链条的一致性 + boss 关与普通关的植物分离
//   （2026-10-30 那两个用户实报 bug 的确定性回归）
//
// 运行：node tests\repro_undo_boss.js
// 退出码：0 = 全过；1 = 有断言失败
//
// 要点（为什么这些断言必须存在）：
//   · 撤销以前只回滚两块棋盘数组，链条顺序（slotOrder/loopOrder/…）不回滚
//     -> 拖过 chip 再 Ctrl+Z，链被拆成两段、顺序乱掉（用户："落子撤销后
//        重新落子，顺序链结构会不一致"）。
//   · 撤销栈以前不认表/作业集，切表后 Ctrl+Z 会把上一张表的棋盘灌进当前表。
//   · boss 关槽位以前是「沿用」时跟着普通关走，普通关换植物会把 boss 关
//     棋盘上已经落好的植物一起改掉（用户："boss 关植物和普通关分离不彻底"）。
// ============================================================
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const JS_DIR = path.join(__dirname, '..', 'static', 'js');

let fails = 0;
function ok(cond, msg) {
    if (cond) { console.log('  ✅ ' + msg); return; }
    fails++;
    console.log('  ❌ ' + msg);
}
function eq(actual, expect, msg) {
    ok(actual === expect, msg + '（实际=' + JSON.stringify(actual) + '，期望=' + JSON.stringify(expect) + '）');
}

// 加载真实编辑器 JS（Node + vm，DOM 全部打桩）
//   opts.renderMutates = true 时，渲染桩**真的会改数据**（模拟真实渲染的副作用，
//   见 HANDOFF §10.8-H）：jobEnsureSeq 补 seq/ord、jobBuildGlobalSeq ->
//   jobGetChainOrder 把「覆盖率修复」补出来的段写回 t[field]。
//   不传就维持原来的「渲染是只读的」桩 —— 老断言的行为一字不改。
function mkSandbox(opts) {
    const renderMutates = !!(opts && opts.renderMutates);
    const sandbox = {
        console,
        document: {
            addEventListener() { }, getElementById() { return null; },
            querySelector() { return null; }, querySelectorAll() { return []; },
            createElement() {
                return { style: {}, appendChild() { }, addEventListener() { },
                    classList: { add() { }, remove() { }, contains() { return false; } } };
            },
            head: { appendChild() { } },
        },
        localStorage: { getItem() { return null; }, setItem() { }, removeItem() { } },
        alert() { }, setTimeout() { return 0; }, clearTimeout() { },
    };
    sandbox.window = sandbox;
    sandbox.globalThis = sandbox;
    vm.createContext(sandbox);
    // ★ 2026-12-11：补上 23（jobGetChainOrder 在这里）——
    //   「拖动后 Ctrl+Z」那一节的渲染副作用要用真实函数，不能只打桩。
    for (const f of ['04-cards.js', '08-board-data.js', '15-board-actions.js', '20-jobset-core.js',
        '21-jobset-levels.js', '22-jobset-chain.js', '23-jobset-end.js', '24-jobset-fields.js', '27a-jobset-steps.js', '27b-jobset-stepcfg.js', '27c-jobset-chain-render.js', '27d-jobset-slots.js', '27e-jobset-hotkeys.js', '27f-jobset-export.js',
        '29-jobset-init.js', '31-jobset-adv.js', '25-jobset-supply.js', '26-jobset-supply-pick.js',
        '34-jobset-layout.js', '42-jobset-batch.js', '47-jobset-overview.js']) {
        try {
            vm.runInContext(fs.readFileSync(path.join(JS_DIR, f), 'utf8'), sandbox, { filename: f });
        } catch (e) {
            console.log('LOAD ' + f + ': ' + e.message);
        }
    }
    // 渲染相关全部打桩；jobSaveLocal 保留真身（撤销记录挂在它上面）
    vm.runInContext(`
renderAllBoards = function(){};
updatePreview = function(){};
var __status = '';
setStatus = function(m){ __status = m; };
jobRenderSeqChains = function(){};
jobRenderSlots = function(){};
jobFillForm = function(){};
jobRenderTabs = function(){};
jobRenderEndParams = function(){};
jobRenderMech = function(){};
jobRenderRefGhosts = function(){};
jobRefreshBossLineupUI = function(){};
` + (renderMutates ? `
// ★ 会改数据的渲染（真实副作用的等价物）：renderBoard 补 seq/ord，
//   jobBuildGlobalSeq -> jobGetChainOrder 把覆盖率修复段写回 t[field]。
var __renderMutate = function () {
  var _b = jobCurrentBoard();
  jobEnsureSeq(_b);
  ['once', 'loop', 'end'].forEach(function (w) {
    jobBuildGlobalSeq(_b, jobTables[currentTable], w);
  });
};
jobRenderSeqChains = __renderMutate;
jobRenderCurrentBoard = __renderMutate;
` : '') + `
jobTables.length = 0;
jobNewTable();
var T = jobTables[0];
plantCache = [
  { name: '豌豆射手', img: 'a.png', rare: 0 },
  { name: '坚果墙',   img: 'b.png', rare: 0 }
];
function cnt(board){ var n=0; board.forEach(function(row){ row.forEach(function(c){ n+=c.length; }); }); return n; }
// 用喂豆当落子动作（不依赖槽位植物），落在指定形态链里
function dropFeed(board, r, c, mode){
  var act = jobBoardActionByArmedNo(9);
  board[r][c].push(jobBoardActionItem(act, mode || 'loop', r, c,
      jobNextSeq(board, 'feed', mode || 'loop')));
  jobSaveLocal();
}
function store(which){ jobStoreSteps(T, which, boardEarly, jobResolveSteps(T, which, boardEarly)); jobSaveLocal(); }
function cellsOf(which){
  return jobResolveSteps(T, which, boardEarly).map(function(s){
    var pl = jobPlacementsOf(boardEarly, s.key, which)[s.gidx];
    return pl ? (pl.item.row + '-' + pl.item.col) : '??';
  }).join(',');
}
function feedSegCount(which){
  return (T[which + 'Order'] || []).filter(function(s){ return s.key === 'feed'; }).length;
}
`, sandbox);
    return sandbox;
}

// ============================================================
// A0. ★ 2026-12-11 用户实报：「顺序链拖动不能撤回」
//
//   走**真实的拖动出口** jobApplyDrop（和 UI 的 drop 事件同一条路），
//   并且让渲染桩**真的改数据**（= 真实页面里 jobEnsureSeq 补 ord、
//   jobGetChainOrder 写回段）。
//
//   病根：jobAfterChainChange 里 jobSaveLocal()（撤销记录点）排在渲染**之前**，
//   记下的是「渲染前」的旧状态；用户按 Ctrl+Z 时 undoBoard 开头那次
//   jobUndoRecord() 发现 sig 变了、又压一条 —— 第一次 Ctrl+Z 只是回到
//   那份"看起来一模一样"的旧状态（白按一下）。就是 HANDOFF §10.8-H 那个坑。
// ============================================================
console.log('A0. 拖动后按一次 Ctrl+Z 就撤回（渲染会改数据也不能白按）');
{
    const s = mkSandbox({ renderMutates: true });
    const r = vm.runInContext(`
dropFeed(boardEarly, 0, 0);           // 喂豆 1-1
dropFeed(boardEarly, 1, 1);           // 喂豆 2-2
store('loop');
jobUndoReset();                        // 从这里起算（基线 = 现在）
var before = cellsOf('loop');
var depth0 = undoStack.length;

// 真实拖动：第 2 步拖到第 1 步前面（走 jobApplyDrop，和 UI 同一条路）
var steps = jobResolveSteps(T, 'loop', boardEarly);
jobApplyDrop({ which: 'loop', kind: 'step', step: steps[1] },
             { t: T, which: 'loop', board: boardEarly, step: steps[0], after: false });
var afterDrag = cellsOf('loop');
var depth1 = undoStack.length;

undoBoard();                           // ← 只按一次
({ before: before, afterDrag: afterDrag, afterUndo1: cellsOf('loop'),
   depth0: depth0, depth1: depth1, status: __status });
`, s);

    eq(r.before, '1-1,2-2', '拖动前链序 = 落子先后');
    eq(r.afterDrag, '2-2,1-1', '拖动生效（第 2 步到了最前面）');
    eq(r.depth1, r.depth0 + 1, '撤销栈只长一条（渲染完数据定型了才记录）');
    eq(r.afterUndo1, '1-1,2-2', '按一次 Ctrl+Z 就撤回拖动（实际=' + r.afterUndo1 + '）');
    ok(/已撤销/.test(r.status || ''), '状态提示：' + r.status);
}

// ============================================================
// A. 落子 -> 拖动重排 -> 撤销 -> 重新落子：链结构必须保持"一段、按序"
// ============================================================
console.log('A. 撤销与链条一致性');
{
    const s = mkSandbox();
    const r = vm.runInContext(`
dropFeed(boardEarly, 0, 0);           // 喂豆 1-1
dropFeed(boardEarly, 1, 1);           // 喂豆 2-2
store('loop');
var before = { cells: cellsOf('loop'), segs: feedSegCount('loop') };
T.loopOrder = [{ key: 'feed', picked: [1, 0] }];     // 拖 chip：块内顺序反转
jobSaveLocal();
var afterDrag = cellsOf('loop');
undoBoard();                                          // 撤销这一次拖拽
var afterUndo = { cells: cellsOf('loop'), segs: feedSegCount('loop'), n: cnt(boardEarly) };
dropFeed(boardEarly, 2, 2);                           // 重新落子
store('loop');
({ before: before, afterDrag: afterDrag, afterUndo: afterUndo,
   final: { cells: cellsOf('loop'), segs: feedSegCount('loop'), n: cnt(boardEarly) } });
`, s);

    eq(r.before.cells, '1-1,2-2', '两个喂豆按落子顺序进链');
    eq(r.afterDrag, '2-2,1-1', '拖动后块内顺序反转（链跟随）');
    eq(r.afterUndo.cells, '1-1,2-2', 'Ctrl+Z 撤销的是"拖动"，链顺序回到拖动前');
    eq(r.afterUndo.n, 2, '撤销拖动不会吃掉落点（仍是 2 个）');
    eq(r.final.n, 3, '重新落子后棋盘 3 个落点');
    eq(r.final.cells, '1-1,2-2,3-3', '重新落子接在链尾，顺序与落子一致');
    eq(r.final.segs, 1, '同槽落点仍是**一段**（不会被拆成两段）');
}

// ============================================================
// A2. 用户原话的最短路径：落子 -> 撤销 -> 重新落子
//     （中间没有拖拽，链也必须仍然是"一段、按序"）
// ============================================================
console.log('A2. 落子 -> 撤销 -> 重新落子（最短路径）');
{
    const s = mkSandbox();
    // ★ 这里**不**手动 store()：真实用户只落子、不动链条时，链是由棋盘派生的
    //   （jobResolveSteps 的"补位"分支），segs 还是 null。所以撤销一步就该
    //   撤掉最后一个落子。
    const r = vm.runInContext(`
dropFeed(boardEarly, 0, 0);
dropFeed(boardEarly, 1, 1);
var full = { cells: cellsOf('loop'), n: cnt(boardEarly) };
undoBoard();                          // 撤销掉第二个落子
var mid = { cells: cellsOf('loop'), n: cnt(boardEarly), segs: feedSegCount('loop') };
dropFeed(boardEarly, 0, 2);           // 重新落子（换一格）
({ full: full, mid: mid, final: { cells: cellsOf('loop'), n: cnt(boardEarly), segs: feedSegCount('loop') } });
`, s);
    eq(r.full.n, 2, '落子后 2 个落点');
    eq(r.mid.n, 1, '撤销后只剩 1 个落点');
    eq(r.mid.cells, '1-1', '撤销后链只剩第 1 个落点');
    eq(r.final.n, 2, '重新落子后 2 个落点');
    eq(r.final.cells, '1-1,1-3', '重新落子接在链尾（顺序 = 落子先后）');
    eq(r.final.segs, 0, '同槽落点仍是一段（派生视图不会把同槽拆开）');
}

// ============================================================
// A3. 撤销 -> 重做：必须完全回到撤销前
// ============================================================
console.log('A3. 撤销 -> 重做');
{
    const s = mkSandbox();
    const r = vm.runInContext(`
dropFeed(boardEarly, 2, 2);
store('loop');
var before = { cells: cellsOf('loop'), n: cnt(boardEarly) };
T.loopOrder = [{ key: 'feed', picked: [] }];      // 造一个明显的改动（清空链）
jobSaveLocal();
undoBoard();
redoBoard();
({ before: before, after: { cells: cellsOf('loop'), n: cnt(boardEarly) } });
`, s);
    eq(r.after.n, r.before.n, '重做后落点数与撤销前一致');
    eq(r.after.cells, r.before.cells, '重做后链与撤销前一致');
}

// ============================================================
// B. 撤销栈不跨表：切表后 Ctrl+Z 绝不把上一张表的棋盘灌进来
// ============================================================
console.log('B. 撤销栈不跨表 / 不跨作业集');
{
    const s = mkSandbox();
    const r = vm.runInContext(`
dropFeed(boardEarly, 4, 8);           // 表1 落子
store('loop');
var t1 = cnt(boardEarly);
jobNewTable();                        // 新建表2
jobLoadTable(1, true);
var t2Before = { n: cnt(boardEarly), cells: cellsOf('loop'), depth: undoStack.length };
undoBoard();                          // 表2 上按 Ctrl+Z
var t2After = { n: cnt(boardEarly), cells: cellsOf('loop') };
({ t1: t1, t2Before: t2Before, t2After: t2After });
`, s);
    eq(r.t1, 1, '表1 有 1 个落点');
    eq(r.t2Before.n, 0, '切到表2 后棋盘是空的');
    eq(r.t2After.n, 0, '表2 上 Ctrl+Z 不会把表1 的落点灌进来');
    eq(r.t2After.cells, '', '表2 的链仍然是空的');
}

// ============================================================
// C. boss 关与普通关植物分离
//    C1 boss 落子 = 固化成显式覆盖
//    C2 普通关换植物不动 boss 棋盘
//    C3 普通关清槽不动 boss 棋盘
// ============================================================
console.log('C. boss 关 / 普通关植物分离');
{
    const s = mkSandbox();
    const r = vm.runInContext(`
T.slots[3] = '豌豆射手';
jobLoadTable(0, true);
placePlantOnBoard(boardEarly, 3, 0, 0);      // 普通关落一株
jobSaveLocal();
var inheritBefore = (T.bossSlots || {})[3] === undefined;
placePlantOnBoard(boardLate, 3, 1, 1);       // boss 关落一株（此刻还是"沿用"）
jobSaveLocal();
var frozen = {
  override: T.bossSlots[3],
  bossBoard: (boardLate[1][1][0] || {}).label,
  bossName: jobSlotNameCtx(T, 3, true)
};
// 普通关把槽3 换成坚果墙（走 jobConfirmPick 的同一条同步路径）
T.slots[3] = '坚果墙';
jobSyncNormalSlotPlant(3, '坚果墙');
jobSaveLocal();
var afterChange = {
  bossBoard: (boardLate[1][1][0] || {}).label,
  bossName: jobSlotNameCtx(T, 3, true),
  normalBoard: (boardEarly[0][0][0] || {}).label,
  normalName: jobSlotNameCtx(T, 3, false),
  differ: jobBossSlotsDiffer(T)
};
// 普通关清空槽3：boss 关棋盘不受影响
T.slots[3] = '';
jobClearNormalSlot(3);
jobSaveLocal();
var afterClear = {
  bossBoard: (boardLate[1][1][0] || {}).label,
  bossName: jobSlotNameCtx(T, 3, true),
  normalBoardCount: cnt(boardEarly)
};
({ inheritBefore: inheritBefore, frozen: frozen, afterChange: afterChange, afterClear: afterClear });
`, s);

    ok(r.inheritBefore, 'C1 落子前 boss 槽3 是「沿用」状态');
    eq(r.frozen.override, '豌豆射手', 'C1 boss 落子后固化成显式覆盖（值=那一刻的植物）');
    eq(r.frozen.bossBoard, '豌豆射手', 'C1 boss 棋盘显示这株植物');
    eq(r.afterChange.bossBoard, '豌豆射手', 'C2 普通关换成坚果墙后，boss 棋盘仍是豌豆射手');
    eq(r.afterChange.bossName, '豌豆射手', 'C2 boss 有效植物名仍是豌豆射手');
    eq(r.afterChange.normalBoard, '坚果墙', 'C2 普通关棋盘跟着槽位变坚果墙');
    eq(r.afterChange.normalName, '坚果墙', 'C2 普通关有效植物名是坚果墙');
    ok(r.afterChange.differ, 'C2 此时 boss 与普通关不一致 -> 应走 boss 独立阵容');
    eq(r.afterClear.bossBoard, '豌豆射手', 'C3 普通关清空槽3 后，boss 关棋盘仍是豌豆射手');
    eq(r.afterClear.bossName, '豌豆射手', 'C3 boss 有效植物名仍是豌豆射手');
    eq(r.afterClear.normalBoardCount, 0, 'C3 普通关棋盘已清空');
}

// ============================================================
// D. 失败后行为：**每张表单独设**（2026-11-02）
//    缺省 '' = 跟随 MAA 全局选项（runtime 不注入 -> 旧作业集行为一字不差）
// ============================================================
console.log('D. 失败后行为（failAfter 每表独立）');
{
    const s = mkSandbox();
    const r = vm.runInContext(`
      jobTables.length = 0; jobNewTable(); jobNewTable();
      var dft = jobTables[0].failAfter;
      var norm = {
        empty: jobNormFailAfter(''),
        stop:  jobNormFailAfter('stop'),
        reset: jobNormFailAfter('reset'),
        cont:  jobNormFailAfter('continue'),
        bad:   jobNormFailAfter('乱写'),
        cn:    jobNormFailAfter('重置后继续打'),
        undef: jobNormFailAfter(undefined),
        nul:   jobNormFailAfter(null)
      };
      // 两张表互不影响
      jobTables[0].failAfter = 'reset';
      jobTables[1].failAfter = 'continue';
      ({ dft: dft, norm: norm,
         t0: jobTables[0].failAfter, t1: jobTables[1].failAfter });
`, s);
    ok(r.dft === 'stop', 'D1 新建表默认「停止任务」（MAA 那个 option 已删，默认由网页定）');
    ok(JSON.stringify([r.norm.stop, r.norm.reset, r.norm.cont])
        === JSON.stringify(['stop', 'reset', 'continue']),
        'D2 三个合法值原样保留（实际=' + JSON.stringify([r.norm.stop, r.norm.reset,
            r.norm.cont]) + '）');
    ok(r.norm.empty === 'stop' && r.norm.bad === 'stop' && r.norm.cn === 'stop',
        'D3 空串 / 非法值 / 中文显示名 -> 一律归一成 stop（绝不落非法值进 JSON）');
    ok(r.norm.undef === 'stop' && r.norm.nul === 'stop',
        'D4 undefined / null（旧作业集没这个字段）-> stop = 与旧行为一致');
    ok(r.t0 === 'reset' && r.t1 === 'continue',
        'D5 每张表各自独立，互不覆盖');
}

// ============================================================
// E. 表设置总览（47-jobset-overview.js）：数据层 + 写入口
//    jobOverviewTables() 读、jobOverviewApply() 写 —— 都不碰 DOM，所以能在这里测。
// ============================================================
console.log('E. 表设置总览（jobOverviewTables / jobOverviewApply）');
{
    const s = mkSandbox();
    const r = vm.runInContext(`
      jobTables.length = 0; jobNewTable(); jobNewTable();
      jobTables[0].failAfter = 'reset';
      jobTables[0].lineupMode = 'deck'; jobTables[0].deckNo = 3;
      jobTables[0].slots = { 1: '豌豆射手', 2: '向日葵' };
      jobTables[0].supplyPicks = [
        { id: 'all', name: '全部植物', img: '全部植物.png' },
        { id: 'orange', name: '橙色植物', img: '橙色植物.png' },
        { id: 'artifact', name: '神器', img: '神器.png' },
        { id: 'view', name: '查看', img: '查看.png', pinned: true }   // ★ 无顺序项
      ];
      jobTables[1].bossLineupMode = 'deck'; jobTables[1].bossDeckNo = 5;
      var ovRows = jobOverviewTables();
      // 写入口：改第 2 张表的 失败后 + boss 编队号（越界要夹住）
      var ok1 = jobOverviewApply(1, 'failAfter', 'continue');
      var ok2 = jobOverviewApply(1, 'bossDeckNo', 99);
      var ok3 = jobOverviewApply(1, 'bossDeckNo', 99);   // 第二次没变 -> false
      var ok4a = jobOverviewApply(1, 'lineupMode', 'deck'); // 先切成编队
      var ok4 = jobOverviewApply(1, 'lineupMode', '乱写');  // 再喂非法值 -> 归一成 plants
      var ok5 = jobOverviewApply(99, 'failAfter', 'stop'); // 越界表 -> false
      // 补给：按指定表 toggle（第 1 张表）
      var sup0 = jobSupplyList(jobTables[0]).length;
      var supAdd = jobOverviewToggleSupply(0, 'cucumber');       // 未选 -> 追加
      var sup1 = jobSupplyList(jobTables[0]).length;
      var supLast = jobSupplyList(jobTables[0])[sup1 - 1].id;    // 追加到末尾
      var supDel = jobOverviewToggleSupply(0, 'cucumber');       // 再点 -> 取消
      var sup2 = jobSupplyList(jobTables[0]).length;
      var supBad = jobOverviewToggleSupply(0, '不存在的补给');
      var ovRows2 = jobOverviewTables();
      ({ n: ovRows.length, row0: ovRows[0], row1: ovRows[1],
         ok1: ok1, ok2: ok2, ok3: ok3, ok4a: ok4a, ok4: ok4, ok5: ok5,
         sup0: sup0, supAdd: supAdd, sup1: sup1, supLast: supLast,
         supDel: supDel, sup2: sup2, supBad: supBad,
         after1: ovRows2[1] });
`, s);
    ok(r.n === 2, 'E1 每张表一条记录（2）');
    eq(r.row0.name, '表1', 'E2 记录带表名');
    ok(r.row0.plants === 2, 'E3 植物数只数有名字的槽');
    ok(r.row0.supplyOrdered.length === 3 && r.row0.supplyPinned.length === 1,
        'E4 补给分两类：3 项有序 + 1 项无顺序（查看）');
    ok(r.row0.lineupMode === 'deck' && r.row0.deckNo === 3,
        'E5 选卡方式 + 编队号');
    ok(r.row1.bossLineupMode === 'deck' && r.row1.bossDeckNo === 5,
        'E6 boss 关阵容方式 + boss 编队号');
    ok(r.ok1 === true && r.after1.failAfter === 'continue',
        'E7 写入口：改失败后 -> 真的写进表');
    ok(r.ok2 === true && r.after1.bossDeckNo === 6,
        'E8 写入口：编队号 99 夹到 6');
    ok(r.ok3 === false, 'E9 写入口：值没变返回 false（不产生无意义记录点）');
    ok(r.ok4a === true && r.ok4 === true && r.after1.lineupMode === 'plants',
        'E10 写入口：非法换阵方式归一成 plants（实际=' + r.after1.lineupMode + '）');
    ok(r.ok5 === false, 'E11 写入口：越界表号直接忽略');
    ok(r.sup0 === 4 && r.supAdd === true && r.sup1 === 5,
        'E12 补给：点未选 -> 追加一项（4 -> 5）');
    ok(r.supLast === 'cucumber', 'E13 补给：新加的排在最后（顺序 = 点击顺序）');
    ok(r.supDel === true && r.sup2 === 4,
        'E14 补给：再点一次 -> 取消（5 -> 4）');
    ok(r.supBad === false, 'E15 补给：不存在的项直接忽略');
}

// ============================================================
// F. 重开换表 / 特殊表派生（2026-11-02）
// ============================================================
console.log('F. 重开换表（onRestart + 特殊表派生 + 保存校验）');
{
    const s = mkSandbox();
    const r = vm.runInContext(`
      jobTables.length = 0; jobNewTable(); jobNewTable(); jobNewTable();
      var jn = {
        ok:   jobNormOnRestart({ count: 3, to: 2 }),
        zero: jobNormOnRestart({ count: 0, to: 0 }),
        bad:  jobNormOnRestart({ count: -5, to: 'x' }),
        nul:  jobNormOnRestart(null)
      };
      jobTables[0].onRestart = { count: 3, to: 3 };       // 表1 -> 表3（表3 变特殊表）
      var ref3 = jobTablesReferencing(3);
      var ref1 = jobTablesReferencing(1);
      var sp = [jobTableIsSpecial(0), jobTableIsSpecial(1), jobTableIsSpecial(2)];
      jobTables[2].onRestart = { count: 2, to: 9 };       // 悬空引用
      var errDangling = jobValidateOnRestart();
      jobTables[2].onRestart = { count: 0, to: 0 };
      // ★ 撞车检查只在「非图层模式」生效（图层模式按 levels 优先级盖，不看 from_level）
      jobTables.forEach(function (t) { t.levels = null; });
      jobTables[0].from_level = 1; jobTables[1].from_level = 1;   // 两张普通表撞车
      var errClash = jobValidateOnRestart();
      var froms = jobTables.map(function (t, i) {
        return { n: i + 1, from: t.from_level, sp: jobTableIsSpecial(i),
                 cnt: jobNormOnRestart(t.onRestart).count };
      });
      var okSelf = jobOverviewApply(0, 'onRestartTo', '1');       // 自引用
      var afterSelf = jobNormOnRestart(jobTables[0].onRestart);
      var okCnt = jobOverviewApply(0, 'onRestartCount', 5);
      var afterCnt = jobNormOnRestart(jobTables[0].onRestart);
      // 模式：不换表 -> 清空；重开 n 次后换表 -> 次数最低 1
      var okModeOff = jobOverviewApply(0, 'onRestartMode', '0');
      var afterModeOff = jobNormOnRestart(jobTables[0].onRestart);
      var okModeOn = jobOverviewApply(0, 'onRestartMode', '1');
      var afterModeOn = jobNormOnRestart(jobTables[0].onRestart);
      var okCntZero = jobOverviewApply(0, 'onRestartCount', 0);   // 填 0 -> 抬到 1
      var afterCntZero = jobNormOnRestart(jobTables[0].onRestart);
      ({ jn: jn, ref3: ref3, ref1: ref1, sp: sp, froms: froms,
         errDangling: errDangling, errClash: errClash,
         okSelf: okSelf, afterSelf: afterSelf, okCnt: okCnt, afterCnt: afterCnt,
         okModeOff: okModeOff, afterModeOff: afterModeOff,
         okModeOn: okModeOn, afterModeOn: afterModeOn,
         afterCntZero: afterCntZero });
`, s);
    ok(r.jn.ok.count === 3 && r.jn.ok.to === 2, 'F1 onRestart 归一化：合法值原样');
    ok(r.jn.zero.count === 0 && r.jn.zero.to === 0, 'F2 0/0 = 不切换');
    ok(r.jn.bad.count === 0 && r.jn.bad.to === 0 && r.jn.nul.count === 0,
        'F3 非法值 / null -> 全部归 0');
    ok(JSON.stringify(r.ref3) === JSON.stringify([1]),
        'F4 jobTablesReferencing(3) = [1]（表1 指向表3）');
    ok(r.ref1.length === 0, 'F5 没人指向表1');
    ok(JSON.stringify(r.sp) === JSON.stringify([false, false, true]),
        'F6 被引用即特殊表（表3 特殊，表1/表2 普通）');
    ok(r.errDangling.length === 1 && r.errDangling[0].indexOf('不存在') >= 0,
        'F7 保存校验：悬空引用被抓（实际=' + JSON.stringify(r.errDangling) + '）');
    ok(r.errClash.length >= 1 && r.errClash.join(' ').indexOf('起始关卡') >= 0,
        'F8 保存校验：两张普通表起始关卡撞车被抓（实际=' + JSON.stringify(r.errClash)
        + ' 表状态=' + JSON.stringify(r.froms) + '）');
    ok(r.okSelf === true && r.afterSelf.to === 0,
        'F9 总览写入口：目标设成自己 -> 被置 0（实际 to=' + r.afterSelf.to + '）');
    ok(r.okCnt === true && r.afterCnt.count === 5, 'F10 总览写入口：改重开次数生效');
    ok(r.okModeOff === true && r.afterModeOff.count === 0 && r.afterModeOff.to === 0,
        'F11 模式切「不换表」-> count/to 都清 0');
    ok(r.okModeOn === true && r.afterModeOn.count === 1,
        'F12 模式切「重开 n 次后换表」-> 次数最低抬到 1（实际=' + r.afterModeOn.count + '）');
    ok(r.afterCntZero.count === 1, 'F13 次数填 0 -> 抬到 1（最低 1）');
}

console.log('G. 布局调层、删除及撤销时，重开目标跟随原表');
{
    const s = mkSandbox();
    const r = vm.runInContext(`
      jobRenderLayout = function(){};
      jobNewTable(); jobNewTable(); jobNewTable();
      jobTables.forEach(function(t, i){ t.label = 'ABCD'[i]; });
      jobTables[0].onRestart = { count: 2, to: 3 };  // A -> C
      jobTables[3].onRestart = { count: 5, to: 2 };  // D -> B
      jobLoadTable(2, true);
      function state(){
        var order = jobTables.map(function(t){ return t.label; }).join('');
        return [order, jobTables[currentTable].label, jobTables[0].onRestart.to,
                jobTables[jobTables.length - 1].onRestart.to].join('/');
      }
      jobLayoutMove(2, -1);
      var moved = state();
      jobLayoutUndo();
      var restored = state();
      jobTables[3].onRestart = { count: 0, to: 0 };
      jobLayoutDel(1);                               // 删未引用的 B，C 仍是当前表
      var deleted = state();
      jobLayoutDel(1);                               // 现在的第二张是 C，不能删
      var blocked = state(), message = __status;
      jobLayoutUndo();                               // 拦截不应多占一个撤销点
      var undone = state();
      jobLoadTable(0, true);
      jobLayoutMove(2, -1);                          // A 的表号没变，但目标 C 的表号变了
      undoBoard();                                   // 棋盘撤销不能把 A 的重开目标改回旧号
      var afterBoardUndo = state();
      ({ moved, restored, deleted, blocked, message, undone, afterBoardUndo,
         count: jobTables[0].onRestart.count, errors: jobValidateOnRestart() });
`, s);
    eq(r.moved, 'ACBD/C/2/3', 'G1 两个交换位置的目标都更新表号');
    eq(r.restored, 'ABCD/C/3/2', 'G2 撤销调层恢复表序、引用和当前表');
    eq(r.deleted, 'ACD/C/2/0', 'G3 删前面的表后，当前表和重开目标仍是 C');
    eq(r.blocked, 'ACD/C/2/0', 'G4 不能删除仍被 A 引用的 C');
    ok(r.message.includes('重开换表') && r.message.includes('表1'), 'G5 提示引用来自表1');
    eq(r.undone, 'ABCD/C/3/0', 'G6 一步撤销恢复 B 和原来的引用');
    eq(r.afterBoardUndo, 'ACBD/A/2/0', 'G7 棋盘撤销不会写回旧的重开目标');
    ok(r.count === 2 && !r.errors.length, 'G8 阈值不变，保存校验通过');
}

console.log('G. 布局覆盖与重开换表保持一致');
{
    const s = mkSandbox();
    const r = vm.runInContext(`
      jobNewTable();
      var special = jobTables[0], normal = jobTables[1];
      normal.onRestart = { count: 1, to: 1 };
      normal.cover.picks = [1, 2];
      jobNormalizeCover(normal);
      var before = [jobLevelOwner(1), jobLevelOwner(149), jobUncoveredLevels().length];
      jobLayoutModal = function(){ return { classList: { add: function(){} } }; };
      jobOpenLayout();
      var original = normal.levels.slice();
      jobLoadTable(0, true);
      jobLayoutApplyFx('3');
      jobLayoutClearCur();
      jobLayoutFillRest();
      var protectedLevels = [special.levels.length, normal.levels.length, jobUncoveredLevels().length];
      var controls = { lzStat: {}, lzFillRest: {}, lzFormulaBtn: {}, lzGrid: document.createElement('div') };
      var cells = [];
      controls.lzGrid.appendChild = function(cell){ cells.push(cell); };
      document.getElementById = function(k){ return controls[k] || null; };
      jobRenderLayout();
      var blocked = controls.lzFillRest.disabled && controls.lzFormulaBtn.disabled
                    && cells.length === 149 && cells.every(function(c){return c.disabled;})
                    && controls.lzStat.textContent.includes('仅在重开时换入');
      var overview = jobOverviewTables()[0].range;
      jobLoadTable(1, true);
      jobLayoutFillRest();
      var filled = [jobLevelOwner(149), jobUncoveredLevels().length, special.levels.length,
                    controls.lzFillRest.disabled];
      jobLayoutUndo();
      var undone = [normal.levels.length, special.levels.length];
      special.onRestart = {count: 2, to: 2};
      special.cover.picks = [2, 4]; normal.cover.picks = [1, 3];
      jobTables.forEach(jobNormalizeCover);
      var cycle = [1,2,3,4].map(function(lv){ return jobLevelOwner(lv); });
      normal.onRestart.count = 0;
      var off = [jobLevelOwner(2), jobLevelOwner(3)];
      ({ before, original, protectedLevels, blocked, filled, undone, cycle, off, overview });
    `, s);
    eq(String(r.before), '1,-1,147', '特殊表在前也不能遮住普通表或填补空关');
    eq(String(r.original), '1,2', '打开布局不会把普通表的关卡删掉');
    eq(String(r.protectedLevels), '149,2,147', '特殊表保留原覆盖，不能抢关、清空或补齐');
    ok(r.blocked, '当前选中特殊表时有说明，禁用布局编辑');
    eq(r.overview, '仅在重开时换入', '总览不把重开换入表计为关卡覆盖');
    eq(String(r.filled), '1,0,149,false', '普通表一键补齐，特殊表保留原覆盖');
    eq(String(r.undone), '2,149', '撤销补齐不影响特殊表');
    eq(String(r.cycle), '1,0,1,0', '全表互引时按关卡选初始表');
    eq(String(r.off), '0,-1', '关闭重开规则后重新计算关卡归属');
}

{
    const s = mkSandbox();
    const r = vm.runInContext(`
      jobNewTable();
      jobTables[currentTable].onRestart = {count: 2, to: 1};
      var mode = {value:'0', addEventListener: function(k,fn){ this[k]=fn; }};
      var target = {value:'1', addEventListener: function(){}};
      document.getElementById = function(k) {
         return ({earlyEndOnRestartMode: mode, earlyEndOnRestartTo: target})[k] || null;
      };
      jobBindEndParams(); mode.change(); mode.value='1'; mode.change();
      [target.value, jobTables[currentTable].onRestart.to];
    `, s);
    eq(String(r), '0,0', '重开换表先关再开，目标下拉同步清空');
}

console.log('H. 批量换植物和删除的撤销范围');
{
    const s = mkSandbox({ renderMutates: true });
    const r = vm.runInContext(`
      jobNewTable(); // 当前为表2，替换面板只勾表1
      var src = plantCache[0].name, dst = plantCache[1].name;
      jobTables.forEach(function (t) { t.slots[1] = src; });
      currentSlotEditing = 1;
      jobRenderSeqChains(); jobUndoReset();
      dropFeed(boardEarly, 0, 0);
      jobRenderSeqChains(); jobSaveLocal();
      var depth = undoStack.length;
      jobArmReplaceTarget(0, 'normal');
      jobTryApplyReplaceFlow(plantCache[1]);
      var first = T.slots[1], added = undoStack.length - depth;
      T.label = '新表名'; T.deckNo = 4; // 其它入口后改的字段应该保留
      undoBoard();
      var reverted = T.slots[1], count = cnt(boardEarly);
      redoBoard();
      var redone = T.slots[1];
      undoBoard(); jobLoadTable(0); redoBoard();
      ({ src, dst, first, added, reverted, count, redone, switched: T.slots[1],
         name: T.label, deck: T.deckNo });
`, s);
    ok(r.first === r.dst && r.added === 1, 'H1 只换其它表也新增一步');
    ok(r.reverted === r.src && r.count === 1, 'H2 撤销替换，不会撤掉当前表上一次落子');
    ok(r.redone === r.dst && r.name === '新表名' && r.deck === 4, 'H3 重做只改受影响的字段');
    eq(r.switched, r.src, 'H4 切表后不能重做旧操作');
}
{
    const s = mkSandbox({ renderMutates: true });
    const r = vm.runInContext(`
      jobNewTable();
      var src = plantCache[0].name, dst = plantCache[1].name;
      var cur = jobTables[1];
      T.slots[1] = cur.slots[1] = T.bossSlots[1] = src;
      T.slots[2] = '向日葵';
      function item(i, name) {
          return { id: 'card' + i, label: name, plant: { name }, row: 1, col: i, seq: 1, mode: 'once' };
      }
      T.boardEarly[0][0].push(item(1, src));
      T.boardEarly[0][1].push(item(2, T.slots[2]));
      T.boardLate[0][0].push(item(1, src));
      currentSlotEditing = 1; plantPickList = plantCache.slice(); jobClosePicker = function () {};
      jobRenderSeqChains(); jobUndoReset();
      function namesAre(name) {
          return cur.slots[1] === name && T.slots[1] === name && T.bossSlots[1] === name
              && T.boardEarly[0][0][0].plant.name === name && T.boardLate[0][0][0].plant.name === name;
      }
      jobResetReplaceSel(); jobToggleReplaceTarget(0, 'normal');
      jobTryApplyReplaceFlow(plantCache[1]);
      var pending = !!_jobReplacePending && undoStack.length === 1;
      jobConfirmPendingBoss(true);
      var replaced = namesAre(dst) && undoStack.length === 2;
      undoBoard(); var restored = namesAre(src);
      redoBoard(); var replayed = namesAre(dst);
      jobDeletePlantEverywhere(dst);
      function compacted() {
          return !cur.slots[1] && !T.bossSlots[1] && T.slots[1] === '向日葵'
              && T.boardEarly[0][1][0].id === 'card1' && cnt(T.boardLate) === 0;
      }
      var deleted = compacted();
      undoBoard(); var recovered = namesAre(dst) && T.boardEarly[0][1][0].id === 'card2';
      undoBoard(); var both = namesAre(src);
      redoBoard(); redoBoard(); var replayedBoth = compacted();
      ({ pending, replaced, restored, replayed, deleted, recovered, both, replayedBoth });
`, s);
    ok(r.pending && r.replaced, 'H5 普通关和 boss 一起换，确认后只记一次');
    ok(r.restored && r.replayed, 'H6 当前槽和其它表的两侧落点一起撤销和重做');
    ok(r.deleted && r.recovered, 'H7 删除所有表的植物后，撤销能还原压实前的槽号和落点');
    ok(r.both && r.replayedBoth, 'H8 不同批次交错撤销、重做仍按原顺序执行');
}

console.log('I. 布局和棋盘各自撤销');
{
    const s = mkSandbox({ renderMutates: true });
    const r = vm.runInContext(`
      jobRenderLayout = function () {};
      jobNewTable(); jobLoadTable(0);
      jobTables.forEach(function (t) { t.slots[1] = 'A'; });
      jobRenderSeqChains(); jobUndoReset();
      jobApplyReplaceNow('A', 'B', [{ table: 1, side: 'normal' }], [], false);
      jobLayoutClearCur(); jobLayoutUndo();
      var restored = jobTables[0].levels.length === 149 && jobTables[1].slots[1] === 'B';
      undoBoard();
      var reverted = jobTables[1].slots[1];
      jobLayoutClearCur(); jobLayoutUndo();
      jobTables[1] = JSON.parse(JSON.stringify(jobTables[1])); // 同号同内容，换了对象
      redoBoard();
      var replayed = jobTables[1].slots[1];
      jobTables[1].slots[1] = 'C'; // 内容确实已变，不能把旧快照硬写回去
      undoBoard();
      ({ restored, reverted, replayed, untouched: jobTables[1].slots[1] });
`, s);
    ok(r.restored, 'I1 撤销清空覆盖，批量替换仍有效');
    eq(r.reverted, 'A', 'I2 再撤销棋盘可还原跨表替换');
    eq(r.replayed, 'B', 'I3 撤销布局后仍可在同内容的新表对象上重做');
    eq(r.untouched, 'C', 'I4 目标字段已另行修改时拒绝覆盖');
}
{
    const s = mkSandbox({ renderMutates: true });
    const r = vm.runInContext(`
      jobRenderLayout = function () {};
      jobRenderSeqChains(); jobUndoReset();
      dropFeed(boardEarly, 0, 0);
      jobRenderSeqChains(); jobSaveLocal(); // 定时器未触发，表里还是旧棋盘
      var stale = cnt(T.boardEarly) === 0;
      jobLayoutClearCur(); jobLayoutUndo();
      var preserved = cnt(boardEarly);
      jobLayoutAdd();
      var fresh = currentTable === 1 && cnt(boardEarly) === 0 && undoStack.length === 1;
      undoBoard();
      var isolated = cnt(boardEarly) === 0 && !redoStack.length;
      jobLayoutUndo(); undoBoard();
      ({ stale, preserved, fresh, isolated, restored: currentTable === 0
          && jobTables.length === 1 && cnt(boardEarly) === 1 && !redoStack.length });
`, s);
    ok(r.stale && r.preserved === 1, 'I5 未写入缓存的最新落子不会随布局撤销消失');
    ok(r.fresh && r.isolated, 'I6 新表的撤销基线只含空棋盘');
    ok(r.restored, 'I7 撤销新增表后，恢复原棋盘并隔离新旧撤销栈');
}

console.log('J. 棋盘落子、切链和删除共用多链计划');
function mkPlacementSandbox() {
    const s = mkSandbox();
    vm.runInContext(fs.readFileSync(path.join(JS_DIR, '53-jobset-blocks.js'), 'utf8'), s);
    s.document.createElement = require('./harness').mkEl;
    vm.runInContext(`
      var grid = document.createElement('div'), placementStatus = document.createElement('span');
      document.getElementById = id => id === 'grid' ? grid : id === 'jobStatus' ? placementStatus : null;
      jobCardBgPath = () => '';
      enableTooltip = () => {};
      function place(board, slot, r, c) {
          if (!placePlantOnBoard(board, slot, r, c)) return false;
          renderBoard('grid', board, board === boardLate);
          jobSaveLocal();
          return true;
      }
      function exportedBlocks(boss) {
          jobSaveCurrentBoard();
          return jobExportChains(T, boss ? T.boardLate : T.boardEarly, boss).chain_blocks.blocks;
      }
    `, s);
    return s;
}
{
    const s = mkPlacementSandbox();
    const r = vm.runInContext(`
      T.slots[1] = '坚果墙';
      T.slotModes = {card1:'end',feed:'loop'}; // 旧字段不能决定新落点去向
      var before = jobUndoSnapshot().sig;
      var blank = jobPlacementTargets(T, false).map(x=>x.name).join(',');
      var invalid = !placePlantOnBoard(boardEarly, 2, 0, 0) && before === jobUndoSnapshot().sig;
      jobChoosePlacement(T, 'feed', '', false);
      place(boardEarly, 9, 0, 0);
      var unassigned = !T.blockPlan.blocks[0].actions.length && !boardEarly[0][0][0].blockRef;
      undoBoard();
      var restored = !T.blockPlan && cnt(boardEarly) === 0;
      redoBoard();
      var plan = jobNormalizeBlockPlan({version:1, blocks:[
        {id:'skip',enabled:false,actions:[]}, {id:'a',name:'起手',actions:[]},
        {id:'zero',loop:true,rule:'count',count:0,actions:[]}, {id:'b',name:'补种',finishing:true,actions:[]}
      ]}, false);
      jobSetBlockPlan(T, false, plan, boardEarly);
      jobUndoReset();
      var signature = jobUndoSnapshot().sig;
      var options = jobPlacementTargets(T, false).map(x=>x.index).join(',');
      jobArmedSlot = 1;
      var cycle = [];
      for (var i=0; i<4; i++) {
        jobCycleSlotOrChain();
        cycle.push(jobPlacementTarget(T, 'card1').id);
      }
      var clean = jobUndoSnapshot().sig === signature && undoStack.length === 1;
      var isolated = jobPlacementTarget(T, 'card1', true).id === 'once'
          && jobPlacementTarget(T, 'feed').id === ''
          && jobPlacementTarget(JSON.parse(JSON.stringify(T)), 'card1').id === 'a';
      var chip = document.createElement('div');
      jobAddPlacementPicker(chip, T, 1, jobPlacementTargets(T), false);
      var picker = chip.children[0];
      var picked = picker.value === 'b' && picker.children.map(o => o.value).join(',') === 'a,b,'
          && picker.dataset.chainType === 'end'
          && picker.children.map(o => o.dataset.chainType).join(',') === 'once,end,unused';
      picker.value = 'a';
      picker.dispatchEvent({type:'change'});
      picked = picked && jobPlacementTarget(T, 'card1').id === 'a' && placementStatus.textContent.includes('起手');
      for (var i=0; i<7; i++) chip.dispatchEvent({type:'contextmenu',preventDefault(){}});
      clean = clean && picked && jobPlacementTarget(T, 'card1').id === 'b'
          && jobUndoSnapshot().sig === signature && undoStack.length === 1;
      T.blockPlan.blocks.reverse();
      T.blockPlan.blocks[0].name = '改名';
      var target = jobPlacementTarget(T, 'card1');
      jobChoosePlacement(T, 'feed', 'a');
      place(boardEarly, 1, 1, 1);
      place(boardEarly, 9, 1, 1);
      var actions = () => exportedBlocks(false)
          .map(b=>b.actions.map(a=>a.key).join('+')).join(',');
      var ordered = actions();
      undoBoard(); var undone = actions();
      redoBoard(); var redone = actions();
      T.blockPlan.blocks[2].actions.push({...T.blockPlan.blocks[0].actions[0]});
      jobSaveLocal();
      var n = jobPurgeSlotOnBoard(boardEarly, 1);
      jobSaveLocal();
      var purged = T.blockPlan.blocks.map(b=>b.actions.length).join(',');
      undoBoard(); var back = actions();
      clearBoard(false); jobSaveLocal();
      var cleared = !T.blockPlan.blocks.some(b=>b.actions.length);
      undoBoard(); var recovered = actions();
      T.blockPlan.blocks[0].enabled = false;
      var fallback = jobPlacementTarget(T, 'card1').id;
      ({blank,invalid,unassigned,restored,options,cycle,clean,isolated,target,ordered,undone,
        redone,n,purged,back,cleared,recovered,fallback});
    `, s);
    eq(r.blank, '链 1,未编排', 'J1 新表仅一条链和未编排');
    ok(r.invalid && r.unassigned && r.restored, 'J2 空槽不写计划，首个未编排工具不执行，撤销还原空表');
    eq(r.options, '2,4,0', 'J3 跳过禁用和零轮链，保留实际链号');
    ok(r.clean && r.isolated && r.cycle.join(',') === 'b,,a,b', 'J4 下拉、右键和 F 共用选择，不入撤销栈，槽位、表、关别互相独立');
    ok(r.target.index === 1 && r.target.name === '改名' && r.target.type === 'end' && r.fallback === 'a',
        'J5 按 ID 跟随重排和改名，保留收尾颜色，禁用后回到首个可用链');
    ok(r.ordered === 'card1,,feed,' && r.undone === 'card1,,,'
        && r.redone === r.ordered, 'J6 植物和工具写入各自的链，撤销重做一步对应一次落子');
    ok(r.n === 1 && r.purged === '0,0,1,0' && r.back === 'card1,,feed+card1,',
        'J7 清槽删除所有重复引用，撤销完整恢复');
    ok(r.cleared && r.recovered === r.back, 'J8 清盘与多链同步撤销');
}
{
    const s = mkPlacementSandbox();
    const r = vm.runInContext(`
      T.slots[1] = '坚果墙';
      dropFeed(boardLate, 0, 0, 'loop');
      renderBoard('grid', boardLate, true);
      var first = jobPlacementTarget(T, 'card1', true);
      jobUndoReset();
      place(boardLate, 1, 0, 0);
      var runtime = () => exportedBlocks(true)[0];
      var ordered = runtime().actions.map(a=>a.key).join(',');
      var isolated = !T.blockPlan && T.bossBlockPlan.blocks.length === 1 && runtime().rule === 'forever';
      undoBoard();
      var reverted = !T.bossBlockPlan && cnt(boardLate) === 1 && !boardLate[0][0][0].blockRef
          && jobBossSlotState(T,1) === 'inherit';
      redoBoard();
      jobDeletePlantEverywhere('坚果墙');
      var purged = T.bossBlockPlan.blocks[0].actions.length === 1 && runtime().actions[0].key === 'feed';
      undoBoard();
      ({first,ordered,isolated,reverted,purged,recovered:runtime().actions.length});
    `, s);
    ok(r.first.id === 'loop' && r.ordered === 'feed,card1' && r.isolated,
        'J9 旧 Boss 作业首次落子保留循环，已有动作不丢失，新动作不重复');
    ok(r.reverted && r.purged && r.recovered === 2, 'J10 撤销首次落子恢复沿用，批量删除支持多链撤销');
}
{
    const s = mkPlacementSandbox();
    const r = vm.runInContext(`
      place(boardEarly, 9, 0, 0);
      const first = T.blockPlan.blocks[0];
      T.blockPlan.blocks.push({...first, id:'other', name:'另一条链', loop:true, actions:[...first.actions]});
      renderBoard('grid', boardEarly, false);
      const cell = grid.children[0], tag = cell.children[0];
      var opened = 0, cleared = 0;
      jobOpenCellQueue = () => ++opened;
      jobCellQueueClear = () => ++cleared;
      const menu = ctrlKey => cell.dispatchEvent({type:'contextmenu', ctrlKey, preventDefault(){}});
      menu(false);
      const safe = opened === 1 && cleared === 0;
      menu(true);
      ({safe, cleared, type:tag.children.at(-1).dataset.chainType, text:tag.children.at(-1).textContent, title:tag.title});
    `, s);
    ok(r.text === '1·1+' && r.type === 'once' && r.title.includes('另一条链 · 循环'),
        'J11 单一落点被多链引用时，角标使用首次位置的类型色，提示列出全部链和类型');
    ok(r.safe && r.cleared === 1, 'J12 右键打开多个引用，Ctrl+右键才会直接清格');
}

console.log('');
if (fails) {
    console.log('❌ 共 ' + fails + ' 条断言失败');
    process.exit(1);
}
console.log('✅ 全部通过（撤销/链条一致性 + boss 关植物分离）');

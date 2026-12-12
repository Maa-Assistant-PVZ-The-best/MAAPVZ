// node tests/repro_blocks.js —— 自由链、旧三链和两侧棋盘的持久化回归。
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const { mkEl, eq, ok, done } = require('./harness');
const storage = new Map();
const s = {
    console, eq, ok,
    document: { addEventListener() {}, getElementById: () => null, querySelector: () => null,
        querySelectorAll: () => [], createElement: mkEl, head: mkEl('head'), body: mkEl('body') },
    localStorage: { getItem: k => storage.get(k), setItem: (k, v) => storage.set(k, v) },
    setTimeout() { return 1; }, clearTimeout() {}, addEventListener() {}, plantRarityFilter: '',
    jobGetWorld: () => '', jobGetSubWorlds: () => [], jobSetWorldUI() {}
};
s.window = s;
vm.createContext(s);
const run = code => vm.runInContext(code, s);
for (const file of [
    '04-cards.js', '08-board-data.js', '15-board-actions.js', '20-jobset-core.js', '21-jobset-levels.js',
    '22-jobset-chain.js', '23-jobset-end.js', '24-jobset-fields.js', '27a-jobset-steps.js',
    '27f-jobset-export.js', '28-jobset-io.js', '29-jobset-init.js', '31-jobset-adv.js',
    '42-jobset-batch.js', '52-jobset-actions.js', '53-jobset-blocks.js'
]) vm.runInContext(fs.readFileSync(path.join(__dirname, '..', 'static', 'js', file), 'utf8'), s, { filename: file });
s.jobApplyGenericActions(JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'static', 'data', 'action', 'generic.json'), 'utf8')));

run(`
for (const fn of ['renderAllBoards', 'jobRenderCurrentBoard', 'updatePreview', 'setStatus', 'jobRenderSeqChains', 'jobRenderSlots',
    'jobFillForm', 'jobRenderTabs', 'jobSyncForm', 'jobRenderEndParams', 'jobOuterRefreshBadge']) window[fn] = () => {};
jobNewTable();
initBoards();
let t = jobTables[0];
const build = () => jobBuild().tables[0];
const runtime = () => build().non_boss.chain_blocks;
const catalog = () => jobBlockCatalog(t, boardEarly, false);
const draft = () => jobBlockPlan(t, boardEarly, false);
const commit = p => { jobSetBlockPlan(t, false, p); jobSaveLocal(); };
const clone = x => JSON.parse(JSON.stringify(x));
eq(draft().blocks.map(b => [b.name,b.actions.length]), [['单次链',0],['循环链',0],['收尾链',0]], '新表显示三个空板块');
t.slots[1] = '坚果墙';
t.slots[2] = '向日葵';
const plant = seq => ({ id:'card2', label:'向日葵', plant:{name:'向日葵'}, seq, mode:'once' });
boardEarly[0][0].push(plant(1), plant(2));
t.slotOrder = [{key:'card2',from:0,to:null,ms:0,comboWatch:false}, {key:'ga:wait',ms:300}, {key:'ga:wait',ms:300}];
t.loopOrder = [{key:'ga:wait',ms:400}];
t.waitAfter = {'once|card2|0,0|1':2};
const before = jobUndoSnapshot().sig;
eq(draft().blocks[1].rule, 'forever', '无收尾时保留原本的持续循环');
const items = catalog();
eq(items.map(a => [a.source,a.seg.ms,a.seg.waitAfter]), [
    ['once',0,2],['once',0,0],['once',300,undefined],['once',300,undefined],['loop',400,undefined]
], '一个多格段按单落点展开，保留瞬滑、两株独立等待及相同通用动作');
eq(new Set(items.map(a => a.ref)).size, 5, '同格落点与相同通用动作各有独立身份');
eq(catalog().map(a => a.ref),items.map(a => a.ref),'反复预览不换身份');
ok(before === jobUndoSnapshot().sig, '预览不写 seq、ord、引用或撤销记录');
const original = build();
ok(!original.blockPlan && !original.non_boss.chain_blocks && !original.boss.chain_blocks,
    '未启用编排的旧表继续走三链执行');
t.endOrder = [{key:'ga:wait',ms:600}];
t.endPostDelay = 1250;
t.endSubAction = 'once';
t.endSettleMs = 0;
t.endLoopCount = 0;
t.bossEndOrder = [{key:'ga:wait',ms:700}];
t.bossEndAfterAction = 'restart';
const p = draft();
eq([p.blocks[1].rule,p.end.before,p.end.type,p.end.wait,p.end.to],['wave',1.25,'jump',0,'once'],
    '普通关旧末波、收尾与零等待映射到板块');
const bp = jobBlockPlan(t,boardLate,true);
eq([bp.blocks[1].rule,bp.blocks[1].count,bp.end.type,bp.end.wait],['count',0,'restart',0],
    'Boss 不使用末波，沿用旧轮次和等待且独立重开');
jobEnsureSeq(boardEarly);
jobUndoReset();
p.blocks.push({...clone(p.blocks[0]),id:'extra',name:'补种',loop:true,rule:'any',count:3,seconds:1.5,
    clock:'global',cut:'action',gap:0.2,actions:[{ref:items[3].ref,freq:'every',every:2},{ref:items[1].ref,freq:'first',every:1}]});
commit(p);
p.blocks[3].actions.length = 0;
eq(draft().blocks[3].actions.length,2,'提交草稿后修改原对象不会污染计划');
const first = runtime();
eq(first.blocks[3].actions.map(a=>[a.key,a.freq,a.every]),[['ga:wait','every',2],['card2','first',1]],
    '跨板块复用真实动作并写入各自频率');
ok(!build().boss.chain_blocks && !jobHasBlockPlan(t,true), '普通关自由链不启用 Boss 计划');
undoBoard();
ok(!jobHasBlockPlan(t,false) && !boardEarly[0][0][0].blockRef, '一步撤销计划及来源引用');
redoBoard();
ok(JSON.stringify(runtime()) === JSON.stringify(first),'一步重做恢复全部编排和动作');
const boss = jobBlockPlan(t,boardLate,true);
jobSetBlockPlan(t,true,boss);
jobSaveLocal();
eq(build().boss.chain_blocks.blocks[2].actions[0].ms,700,'独立导出 Boss 动作');
const file = clone(jobBuild());
jobFlushLocal();
ok(jobLoadLocal(),'自由链本地缓存可恢复');
t = jobTables[0];
jobLoadTable(0,true);
ok(JSON.stringify(runtime()) === JSON.stringify(first),'缓存恢复后板块、引用和执行数据一致');
jobTables = jobPrepareTables(file.tables,false);
t = jobTables[0];
jobLoadTable(0,true);
ok(JSON.stringify(runtime()) === JSON.stringify(first),'作业文件导入后板块、引用和执行数据一致');
eq(build().non_boss.once_chain[0].cells.length,2,'旧链仍按原合并段导出');
const steps = jobResolveSteps(t,'once',boardEarly);
steps[3].ms = 987;
jobStoreSteps(t,'once',boardEarly,[steps[3],steps[0],steps[1]]);
eq(runtime().blocks[3].actions[0].ms,987,'删除同名动作、调参和重排后仍引用原步骤');
eq(runtime().blocks[0].actions.map(a=>a.ms),[0,0,987],'缺失动作保留编辑引用，执行数据跳过');
const move = jobResolveSteps(t,'once',boardEarly)[0];
ok(jobMoveStepsToChain(t,boardEarly,{which:'once',step:move},'loop',null,false),'原链可把已引用动作移入另一链');
eq(runtime().blocks[3].actions[0].mode,'loop','跨链移动后引用仍指向同一通用动作');
jobDeleteSlotHere({slot:1,side:'normal'});
t.slots[1]='豌豆射手';
eq(runtime().blocks[3].actions[1].label,'豌豆射手','压实后换卡读取当前植物名');
eq(runtime().blocks[0].actions.slice(0,2).map(a=>[a.slot,a.waitAfter]),[[1,2],[1,0]],'压实后同格动作和等待同步改号');
ok(jobResolveSteps(t,'once',boardEarly).every(s=>s.ms===0 && !s.synthesized),
    '压实后使用真实落点身份读取原链参数');
boardEarly[0][0].pop();
boardEarly[0][0].push({...plant(2),id:'card1'});
eq(runtime().blocks[3].actions.length,1,'删除后原位补种、复用 seq 也不冒用原引用');
const newStep = catalog().find(a=>a.seg.slot===1 && a.seg.waitAfter===0);
const changed = draft();
changed.blocks[3].actions.push({ref:newStep.ref,freq:'all',every:1});
commit(changed);
eq(runtime().blocks[3].actions.length,2,'新增落点可从动作目录加入编排');
t.waitAfter['once|card1|0,0|2'] = 4;
const second = jobResolveSteps(t,'once',boardEarly)[1];
ok(jobMoveStepsToChain(t,boardEarly,{which:'once',step:second},'loop',null,false),'同格第二株可独立跨链');
eq([runtime().blocks[0].actions[0].waitAfter,runtime().blocks[3].actions[1].waitAfter],[2,4],
    '跨链搬运同格一株时另一株等待保持原值');
jobNewTable();
jobCopyTableFrom(0,'normal');
ok(jobHasBlockPlan(jobTables[1],false) && !jobHasBlockPlan(jobTables[1],true), '按侧复制只携带勾选侧的编排');
jobCopyTableFrom(0,'boss');
ok(jobHasBlockPlan(jobTables[1],true),'复制 Boss 侧也会携带独立的编排');
jobLoadTable(0);
commit(null);
const reset = build();
ok(!reset.non_boss.chain_blocks && !reset.blockPlan && reset.boss.chain_blocks, '恢复三链只重置当前一侧');
ok(!JSON.stringify([reset.boardEarly,reset.loopOrder,reset.slotOrder]).includes('blockRef'),'恢复后移除附加身份字段');
const other = { slots:{1:'坚果墙',3:'向日葵'}, boardEarly:[], boardLate:[],
    slotOrder: [
        {key:'ga:custom',act:'swipe',from:'甲',to:'乙',ms:0,times:2,comboWatch:false,dslPick:'act',noint:true},
        {key:'ga:form',slot:3,times:2,noint:true},
        {key:'ga:artifact',artName:'葫芦',artBody:'mid'},
        'wait','wait'
    ] };
const extras = jobBlockCatalog(other,other.boardEarly,false);
ok(extras[0].label.includes('甲→乙') && extras[1].label.includes('槽3'),'目录显示自定义动作的坐标和切换形态的槽号');
jobSetBlockPlan(other,false,jobBlockPlan(other,other.boardEarly,false));
const ga = jobExportChains(other,other.boardEarly,false).chain_blocks.blocks[0].actions;
eq([ga[0].ms,ga[0].times,ga[0].noint,ga[0].comboWatch,ga[0].dslPick,ga[2].artName,ga[2].artBody],
    [0,2,true,false,'act','葫芦','mid'],'自定义动作、连击、无间隔组、DSL 和神器参数完整导出');
eq(ga.slice(3).map(a=>a.action),['wait','wait'],'历史字符串中的相同通用动作分别绑定');
jobCompactTable(other,other.boardEarly,other.boardLate);
eq(jobExportChains(other,other.boardEarly,false).chain_blocks.blocks[0].actions[1].slot,2,
    '卡槽压实后已编排的切换形态指向搬动后的植物');
`);
done('自由链与三链动作引用');

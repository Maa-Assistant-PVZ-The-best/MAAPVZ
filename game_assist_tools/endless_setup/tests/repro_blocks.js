// node tests/repro_blocks.js —— 自由链、旧三链和两侧棋盘的持久化回归。
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const { mkEl, eq, ok, done } = require('./harness');
const storage = new Map();
const ids = {
    genActions: mkEl('div'), genActionsBoss: mkEl('div'), genPicker: mkEl('div'),
    gpOk: mkEl('button'), gpBlock: mkEl('label').appendChild(mkEl('select')), gpInserted: mkEl('span')
};
const s = {
    console, eq, ok,
    MutationObserver: class { observe() {} },
    document: { addEventListener() {}, getElementById: id => ids[id] || null, querySelector: () => null,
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
    '27c-jobset-chain-render.js',
    '27f-jobset-export.js', '28-jobset-io.js', '29-jobset-init.js', '30-jobset-generic.js', '31-jobset-adv.js',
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
eq(draft().blocks.map(b => [b.name,b.actions.length]), [['链 1',0]], '空表从一条可编辑的链开始');
// 模型：GPT-6，思考强度：未知
eq([t.endSettleMs, draft().end.wait, jobBlockPlan(t, boardLate, true).end.wait], [60000,60,60],
    '新表普通关和 Boss 关默认等待结算 60 秒');
eq(jobNormalizeBlockPlan({...draft(), end:{}}, false).end.wait, 60, '自由链缺少结算超时时默认 60 秒');
// 模型：GPT-6，思考强度：未知
for (const isBoss of [false,true]) {
    const loop = {id:'last', loop:true, actions:[]};
    const norm = blocks => jobNormalizeBlockPlan({version:1,blocks},isBoss).blocks;
    eq(norm([{...loop,id:'mid'},loop]).map(b => b.rule), ['count','forever'], '缺少条件时仅末尾循环一直执行');
    for (const rule of ['count','time','any','all','forever',...(isBoss ? [] : ['wave'])]) {
        eq(norm([{...loop,rule}])[0].rule,rule,'保留旧文件的显式末链条件 ' + rule);
    }
    const types = blocks => norm(blocks).map((b, i, list) => jobBlockType(b, i, list, isBoss));
    eq(types([{id:'a',actions:[]},{id:'b',actions:[]}]), ['once',isBoss ? 'once' : 'end'], '仅普通关末位单次默认标为收尾');
    eq(types([{id:'a',actions:[],finishing:false}]), ['once'], '显式取消收尾后重读不再标红');
    eq(types([{id:'end',actions:[]},{id:'added',finishing:true,actions:[]}]), ['end','end'], '两侧都保留旧收尾和手选收尾');
}
eq(jobPrepareTables([{}, {endSettleMs:15000}], false).map(x => x.endSettleMs), [60000,15000],
    '导入旧表只补缺失的结算超时，保留已保存的 15 秒');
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

// 普通关仍处于激活状态。用独立的 Boss 草稿验证同格多株、同名等待和无间隔组。
{
    const grid = clone(boardEarly);
    const source = { slots:t.slots, bossSlotOrder:clone(t.slotOrder), bossWaitAfter:clone(t.waitAfter) };
    const initial = JSON.stringify([source, grid]);
    const cached = jobResolveSteps(t, 'once', boardEarly), selected = jobSeqSel;
    const d = jobCreateBlockDraft(source, grid, true);
    d.data[JOB_CHAIN_DRAFT] = {boss:true};
    const read = () => jobResolveSteps(d.data, 'once', d.grid);
    const rows = read();
    eq(rows.map(st => st.uid), jobBlockCatalog(source, grid, true).map(a => a.ref), '草稿使用真实的落点和动作引用');
    ok(jobEditNointGroup(rows,[0,2]).error && !rows.some(st => st.noint), '不连续选择成组失败，不改变步骤');
    ok(jobEditNointGroup(rows,[0,1]).message, '同槽连续两株可组成无间隔组');
    jobStoreSteps(d.data, 'once', d.grid, rows);
    const temp = {...source,...d.data};
    const legacy = jobExportChains(temp, d.grid, true).once_chain;
    eq(legacy.map(seg => [seg.cells.length,!!seg.noint]), [[2,true],[0,false],[0,false]], '旧三链合并同槽落点后仍保留无间隔组');
    jobSetBlockPlan(temp, true, jobBlockPlan(temp, d.grid, true), d.grid);
    const actions = jobExportChains(temp, d.grid, true).chain_blocks.blocks[0].actions;
    eq(actions.map(a => !!a.noint), [true,true,false,false], '自由链展开同槽无间隔组，每株都带标记');
    const reduced = clone(d.grid);
    reduced[0][0].pop();
    ok(!jobBuildChain(temp, reduced, 'once', true)[0].noint, '落点仅剩一株时剔除孤立标记');
    ok(jobEditNointGroup(rows,[1]).message && !rows.some(st => st.noint), '选择组员可以解散整个组');

    jobApplyDrop({which:'once',step:rows[3]}, {t:d.data,which:'once',board:d.grid,step:rows[2]});
    const wait = jobInsertWaitAfter(d.data, 'once', d.grid, rows[3], 300);
    eq(read().slice(2).map(st => st.uid), [rows[3].uid,wait.blockRef,rows[2].uid], '同名等待重排后能在指定动作后插入等待');
    ok(jobMoveStepsToChain(d.data, d.grid, {which:'once',step:rows[0]}, 'loop', null, true), '草稿中的落点可以跨链移动');
    const moved = jobBlockCatalog({...source,...d.data}, d.grid, true).find(a => a.ref === rows[0].uid);
    eq([moved.source,moved.seg.waitAfter], ['loop',2], 'Boss 草稿随落点迁移原链等待');
    ok(_jobLastSteps.once === cached && jobSeqSel === selected && JSON.stringify([source,grid]) === initial,
        '草稿编辑不修改真实棋盘、表和勾选缓存');
}

t.endOrder = [{key:'ga:wait',ms:600}];
t.endPostDelay = 1250;
t.endSubAction = 'once';
t.endSettleMs = 0;
t.endLoopCount = 0;
t.bossEndOrder = [{key:'ga:wait',ms:700}];
t.bossEndAfterAction = 'restart';
const p = draft();
eq(p.blocks.map(jobBlockType), ['once','loop','end'], '旧作业的单次、循环和收尾自动恢复原配色');
eq([p.blocks[1].rule,p.end.before,p.end.type,p.end.wait,p.end.to],['wave',1.25,'jump',0,'once'],
    '普通关旧末波、收尾与零等待映射到板块');
const bp = jobBlockPlan(t,boardLate,true);
eq([bp.blocks.length,bp.blocks[0].id,bp.end.type,bp.end.wait],[1,'end','restart',0],
    'Boss 仅有收尾动作时只显示实际需要的链条，保留重开和零等待');
const bossWithLoop = jobBlockPlan({...t,bossLoopOrder:[{key:'ga:wait',ms:100}]}, boardLate, true);
eq([bossWithLoop.blocks[0].rule,bossWithLoop.blocks[0].count], ['count',0], 'Boss 不使用末波，旧版零轮循环继续跳过');
const waitWave = jobBlockPlan({endOrder:[{key:'ga:wait',ms:600}],endSubAction:'once'},[],false);
eq(waitWave.blocks.map(b => [b.id,b.rule]), [['once','count'],['loop','wave'],['end','count']], '为旧作业保留空跳转目标和空末波等待');
jobEnsureSeq(boardEarly);
jobUndoReset();
p.blocks.push({...clone(p.blocks[0]),id:'extra',name:'补种',loop:true,rule:'any',count:3,seconds:1.5,
    clock:'global',cut:'action',gap:0.2,actions:[{ref:items[3].ref,freq:'every',every:2},{ref:items[1].ref,freq:'first',every:1}]});
commit(p);
p.blocks[3].actions.length = 0;
eq(draft().blocks[3].actions.length,2,'提交草稿后修改原对象不会污染计划');
const first = runtime();
ok(!first.blocks.some(b => 'finishing' in b), '收尾标记不进入执行数据');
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
eq(build().boss.chain_blocks.blocks[0].actions[0].ms,700,'独立导出 Boss 动作');
boss.blocks[0].finishing = false;
boss.blocks.push({id:'tail',name:'自选',finishing:true,actions:[]});
jobSetBlockPlan(t,true,boss);
jobSaveLocal();
const file = clone(jobBuild());
jobFlushLocal();
ok(jobLoadLocal(),'自由链本地缓存可恢复');
t = jobTables[0];
jobLoadTable(0,true);
ok(JSON.stringify(runtime()) === JSON.stringify(first),'缓存恢复后板块、引用和执行数据一致');
eq(jobBlockPlan(t,boardLate,true).blocks.map(jobBlockType), ['once','end'], '缓存恢复自选收尾和旧收尾改成的单次');
jobTables = jobPrepareTables(file.tables,false);
t = jobTables[0];
jobLoadTable(0,true);
ok(JSON.stringify(runtime()) === JSON.stringify(first),'作业文件导入后板块、引用和执行数据一致');
eq(jobBlockPlan(t,boardLate,true).blocks.map(jobBlockType), ['once','end'], '文件保留解除旧收尾标记和新收尾设置');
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

// 复现「加速只在动作来源里出现」：点击真实的确认按钮，检查来源、编排和执行数据。
jobTables = [];
t = jobNewTable();
initBoards();
const target = document.getElementById('gpBlock');
const confirmSpeed = () => document.getElementById('gpOk').dispatchEvent({type:'click'});
jobOpenGenPicker('speed');
// 模型：GPT-6，思考强度：未知
eq([target.dataset.chainType, jobPlacementTargets(t,false)[0].type],['end','end'],'插入动作和棋盘落点都显示末尾单次默认收尾');
confirmSpeed();
eq(runtime().blocks.map(b => b.actions.map(a => a.action)), [['speed']], '首次插入生成单条执行链且只执行一次');
jobSetBlockPlan(t, false, null, boardEarly);
t.slotOrder = [{key:'ga:wait',ms:300}];
const renamed = draft();
renamed.blocks[0].name = '开场';
renamed.blocks.unshift({id:'extra',name:'铺垫',actions:[]},{id:'middle',name:'补给',actions:[]});
commit(renamed);
jobOpenGenPicker('speed');
eq(target.value, 'block:extra', '默认选中首条可用链条，不依赖旧链 ID');
target.value = 'block:once';
confirmSpeed();
confirmSpeed();
const refs = t.slotOrder.map(seg => seg.blockRef);
ok(refs.every(Boolean) && new Set(refs).size === 3, '连续插入的两次加速各有独立引用');
const execution = () => runtime().blocks[2].actions.map(a => a.action);
undoBoard();
eq([t.slotOrder.length,execution()], [2,['wait','speed']], '一次撤销同时撤掉第二个加速及其板块引用');
redoBoard();
const src = jobResolveSteps(t,'once',boardEarly);
jobApplyDrop({which:'once',kind:'step',step:src[2]}, {t,which:'once',board:boardEarly,step:src[0]});
function checkSpeed(label) {
    eq(t.slotOrder.map(seg => seg.blockRef), [refs[2],refs[0],refs[1]], label + '保留来源拖动顺序');
    eq(draft().blocks[2].actions.map(a => a.ref), refs, label + '保留独立编排顺序');
    eq(execution(), ['wait','speed','speed'], label + '两次加速都进入执行数据');
}
checkSpeed('来源前移后');
const saved = clone(jobBuild());
jobFlushLocal();
ok(jobLoadLocal(), '插入加速后能恢复草稿');
t = jobTables[0];
jobLoadTable(0,true);
checkSpeed('草稿重载后');
jobTables = jobPrepareTables(saved.tables,false);
t = jobTables[0];
jobLoadTable(0,true);
checkSpeed('文件重载后');

const restricted = draft();
for (const reason of ['跳过','设为零轮循环','删除']) {
    if (reason === '跳过') restricted.blocks[2].enabled = false;
    if (reason === '设为零轮循环') Object.assign(restricted.blocks[2], {enabled:true,loop:true,count:0,rule:'any'});
    if (reason === '删除') restricted.blocks.pop();
    commit(restricted);
    jobOpenGenPicker('speed');
    eq(target.value, 'block:extra', '改动链条后仍预选可用目标');
    target.value = 'block:once';
    const sig = jobUndoSnapshot().sig;
    confirmSpeed();
    ok( jobUndoSnapshot().sig === sig, '原板块已' + reason + '时未选目标不插入');
}
target.value = 'block:extra';
confirmSpeed();
eq(runtime().blocks[0].actions.map(a => [a.mode,a.action]), [['once','speed']], '可手选另一执行板块，来源仍是单次链');
target.value = 'source';
confirmSpeed();
eq([t.slotOrder.length,runtime().blocks[0].actions.length], [5,1], '仅加入来源时不增加执行次数');
document.querySelector = sel => sel === '.tab.active' ? {dataset:{tab:'late'}} : null;
jobSetBlockPlan(t,true,jobBlockPlan(t,boardLate,true));
jobOpenGenPicker('speed');
// 模型：GPT-6，思考强度：未知
eq([target.dataset.chainType, jobPlacementTargets(t,true)[0].type],['once','once'],'Boss 插入动作和棋盘选链都默认单次');
confirmSpeed();
eq([t.bossBlockPlan.blocks.length, jobBlockLocations(t,boardLate,true).values().next().value[0].type],
    [1,'once'],'Boss 首次添加动作只生成一条单次链，角标不显示收尾');
eq([t.slotOrder.length,runtime().blocks[0].actions.length,build().boss.chain_blocks.blocks[0].actions.map(a=>a.action)],
    [5,1,['speed']], 'Boss 加速只写入本侧来源与编排');
`);
done('自由链与三链动作引用');

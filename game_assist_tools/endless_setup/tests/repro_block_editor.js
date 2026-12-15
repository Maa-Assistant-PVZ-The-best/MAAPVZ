// node tests/repro_block_editor.js — 测面板事件、草稿和写回；数据兼容性由 repro_blocks 覆盖。
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { mkEl, eq, ok, done } = require('./harness');

const root = mkEl('div'), events = mkEl('window');
const fields = new Map();
let invalidInput = null;
function query(sel) {
    if (sel === '.jb-flow input:invalid') return invalidInput;
    if (!fields.has(sel)) {
        const el = mkEl('div');
        el.value = '';
        el.scrollIntoView = el.replaceChildren = () => {};
        el.querySelector = query;
        fields.set(sel, el);
    }
    return fields.get(sel);
}
root.querySelector = query;
root.replaceChildren = () => { root.innerHTML = ''; };
const html = () => query('.jb-flow').innerHTML;
const table = {}, board = [], saves = [];
const saveDialogs = [];
let boss = false, organic = false, pick, clears = 0, sourcesOpened = 0, selection;
const catalog = ['once', 'loop', 'end'].map((source, i) => ({
    source, ref: 'ref-' + i, label: '等待 · ' + i, seg: { type: 'action', action: 'wait' }
}));
const env = {
    console, jobTables: [table], currentTable: 0,
    jobIsBossBoard: () => boss, jobCurrentBoard: () => board,
    jobFrontendIsOrganic: () => organic,
    jobGenericActionById: () => null,
    jobOpenBlockSources() { sourcesOpened++; },
    obOrbit: {
        beginEdit(host, callbacks) {
            ok(host === root, '有机编排复用原舞台的编辑区');
            pick = callbacks.pick;
            this.navigate = callbacks.navigate;
            this.back = callbacks.back;
        },
        showPlan(plan, data, follow, i, j) { selection = [i, j]; },
        endEdit() { clears++; }
    },
    jobEndParams: () => ({ loopN: 3, type: 'count', after: 'settle', settleMs: 15000 }),
    jobUndoRecord() { saves.push('before'); },
    jobRenderSeqChains() { saves.push('render'); },
    updatePreview() { saves.push('preview'); },
    jobSaveLocal() { saves.push('saved'); },
    jobSave() {
        saveDialogs.push({ open: root.classList.contains('open'), blocks: table.blockPlan?.blocks.length || 0 });
    },
    setStatus() {},
    addEventListener: events.addEventListener, removeEventListener: events.removeEventListener,
    document: { getElementById: id => id === 'jobBlockEditor' ? root : null }
};
env.window = env;
vm.createContext(env);
for (const file of ['53-jobset-blocks.js', '54-jobset-block-editor.js']) {
    vm.runInContext(fs.readFileSync(path.join(__dirname, '../static/js', file), 'utf8'), env, { filename: file });
}
// 只替代旧链读取和身份绑定，归一化、三链默认值和应用走真实代码。
env.jobBlockCatalog = () => catalog;
env.jobBlockSources = () => {};
function click(jb, i, extra = {}) {
    const target = { dataset: { jb, ...extra }, closest(sel) {
        if (sel === '[data-jb]') return target;
        if (sel === '[data-i]' && i !== undefined) return { dataset: { i } };
        return null;
    } };
    root.dispatchEvent({ type: 'click', target });
}
function change(field, value) {
    const number = typeof value === 'number';
    const target = Object.assign(mkEl('input'), {
        tagName: number || field === 'block.name' ? 'INPUT' : 'SELECT',
        type: number ? 'number' : 'text', checkValidity: () => true,
        dataset: { field }, value: String(value), valueAsNumber: value
    });
    if (target.tagName === 'INPUT') root.dispatchEvent({ type: 'input', target });
    root.dispatchEvent({ type: 'change', target });
}
function esc() {
    events.dispatchEvent({ type: 'keydown', key: 'Escape', stopPropagation() {}, preventDefault() {} });
}

env.jobOpenBlockEditor();
ok(root.classList.contains('open') && !root.innerHTML.includes('data-jb="space"'), '经典界面只显示链条结构');
ok(root.innerHTML.includes('应用并保存') && root.innerHTML.includes('仅应用') &&
    root.innerHTML.includes('关闭自动应用到草稿') && root.innerHTML.includes('保存作业集后才会用于执行'), '明确区分关闭应用草稿和保存作业集');
eq((html().match(/<article/g) || []).length, 3, '初始展示三个板块');
click('sources');
eq([sourcesOpened, saves], [1, []], '未修改时打开动作来源，无额外保存');
env.jobOpenBlockEditor();
click('append');
change('block.name', '不保存');
click('sources');
ok(!query('.jb-proceed').hidden && sourcesOpened === 1, '打开动作来源前提示先应用草稿');
click('stay');
ok(query('.jb-proceed').hidden && html().includes('data-i="3"'), '留在本页保留新增板块');
click('cancel');
eq([table, saves], [{}, []], '取消不改原表、不占撤销栈');
env.jobOpenBlockEditor();
click('apply');
eq([table, saves, saveDialogs], [{}, [], []], '未修改时仅应用直接退出，不写回、不请求保存');
env.jobOpenBlockEditor();
click('back');
eq([table, saves, saveDialogs], [{}, [], []], '直接关闭没有修改的三链不启用自定义编排');
env.jobOpenBlockEditor();
click('block', 0);
click('mode', 0, {val: 'loop'});
click('mode', 0, {val: 'once'});
click('save');
eq([table, saves, saveDialogs], [{}, [], [{open: false, blocks: 0}]], '旧作业改回原值后只请求打开保存对话框，不启用自由链');
env.jobOpenBlockEditor();
click('step', 1, {step: 0});
click('step-del', 1);
ok(html().includes('没有可执行的动作，将跳过本块'), '普通空块标为跳过');
click('block', 1);
change('block.rule', 'wave');
ok(html().includes('仍会等待末波信号'), '空的末波循环仍然等待信号');
click('mode', 1, {val:'skip'});
ok(!html().includes('仍会等待末波信号'), '主动跳过的末波块不再等待');
click('cancel');
env.jobOpenBlockEditor();
click('append');
change('block.name', '补种 <后排>');
ok(query('.jb-title b').textContent === '补种 <后排>', '改名即时显示');
click('mode', 3, { val: 'loop' });
ok(html().includes('补种 &lt;后排&gt;'), '重绘时名称仍为普通文字');
change('block.rule', 'any');
change('block.count', 5);
change('block.seconds', 3.25);
change('block.clock', 'global');
change('block.gap', 0.5);
click('cut', 3, { val: 'action' });
click('add-step', 3);
click('pick', undefined, { pos: 2 });
click('pick', undefined, { pos: 0 });
click('pick', undefined, { pos: 1 });
click('unpick');
click('add-picked');
click('step', 3, { step: 0 });
change('step.freq', 'every');
change('step.every', 2);
click('step-down', 3);
click('step-copy', 3);
click('step-del', 3);
click('undo');
click('redo');
click('block', 3);
click('block-up', 3);
click('block-copy', 2);
click('block-del', 3);
click('end', 3);
change('end.before', 1.5);
change('end.type', 'jump');
change('end.to', 'block-4');
eq([table, saves], [{}, []], '重排、复制、删除、局部撤销均留在草稿');
click('sources');
click('apply-sources');
ok(sourcesOpened === 2 && !root.classList.contains('open'), '应用并打开动作来源');
eq(saves, ['before','render','preview','saved'], '应用一次，改前留快照，重绘后保存');
const plan = table.blockPlan, edited = plan.blocks[2];
catalog.push({source:'once', ref:'old-speed', label:'加速', seg:{type:'action', action:'speed'}});
env.jobOpenBlockEditor();
ok(query('.jb-source-hint').textContent.includes('「加速」未编排'), '旧表仅在动作来源中有加速时，顺序页提示如何加入');
click('add-step', 0);
ok(query('.jb-list').innerHTML.includes('加速 · 未编排'), '选择来源时能分辨尚未编排的动作');
click('pick', undefined, {pos:3});
click('add-picked');
ok(!query('.jb-source-hint').textContent.includes('未编排'), '加入执行板块后立即清除未编排提示');
click('cancel');
catalog.pop();
env.jobOpenBlockEditor();
click('save');
ok(table.blockPlan === plan && saves.length === 4 && saveDialogs.length === 2, '已有编排未修改时保存也保留对象与撤销历史');
eq([plan.blocks.length, edited.name, edited.count, edited.rule, edited.gap, edited.seconds, edited.clock, edited.cut],
    [4, '补种 <后排>', 5, 'any', 0.5, 3.25, 'global', 'action'], '保存时间与循环退出策略');
eq(edited.actions.map(a => [a.ref, a.freq, a.every]), [['ref-0','all',1],['ref-2','every',2]], '动作跨原链组合、重排及频率');
eq([plan.end.before, plan.end.type, plan.end.to], [1.5,'jump',edited.id], '收尾跳转指向板块身份');
env.jobOpenBlockEditor();
click('block', 2);
click('block-del', 2);
click('back');
ok(root.classList.contains('open') && table.blockPlan === plan, '关闭时也校验跳转目标并保留未完成的编辑');
click('save');
ok(root.classList.contains('open') && query('.jb-msg').textContent.includes('目标板块'), '删除跳转目标后要求重新选择');
eq(saveDialogs.length, 2, '无效跳转目标不会请求保存');
click('restore');
click('cancel');
ok(table.blockPlan === plan, '取消恢复操作保留已保存配置');
env.jobOpenBlockEditor();
click('restore');
click('apply');
ok(!env.jobHasBlockPlan(table, false), '恢复后清空自定义标记');
env.jobOpenBlockEditor();
click('append');
click('save');
eq(saveDialogs[2], {open: false, blocks: 4}, '应用并保存先写回草稿、关闭编辑器，再请求保存');
env.jobOpenBlockEditor();
click('restore');
click('save');
eq(saveDialogs[3], {open: false, blocks: 0}, '恢复默认并保存会清除自由链标记');

const previousWrites = saves.length;
env.jobOpenBlockEditor();
click('append');
change('block.name', '自动应用');
let reported = 0;
invalidInput = { reportValidity() { reported++; } };
click('back');
ok(reported === 1 && root.classList.contains('open') && !table.blockPlan, '非法输入阻止关闭并定位错误');
invalidInput = null;
click('back');
ok(!root.classList.contains('open') && table.blockPlan?.blocks[3].name === '自动应用', '展开设置时点一次关闭就应用');
eq(saves.slice(previousWrites), ['before','render','preview','saved'], '关闭和仅应用共用一次写回和撤销记录');
root.dispatchEvent({ type: 'change', target: Object.assign(mkEl('input'), {dataset: {field: 'block.name'}}) });
env.jobOpenBlockEditor();
click('append');
root.dispatchEvent({ type: 'click', target: root });
ok(table.blockPlan.blocks.length === 5 && !root.classList.contains('open'), '经典版点击遮罩应用后关闭');
env.jobOpenBlockEditor();
click('restore');
esc();
ok(!table.blockPlan && !root.classList.contains('open') && saveDialogs.length === 4, 'Esc 自动应用恢复三链，不打开作业集保存框');

boss = organic = true;
env.jobOpenBlockEditor();
eq(selection, [-1, -1], '有机进入编排直接展示完整星图，不需要单独开启');
pick(1, -1);
ok(html().includes('block.rule') && !html().includes('value="wave"'), '星图定位 Boss 板块，退出条件无末波选项');
pick(1, 0);
ok(html().includes('step.freq'), '星图定位动作');
eq([selection, clears], [[1, 0], 0], '星图同步动作选择并复用同一个渲染器');
change('move', 'end');
click('add-step', 0);
esc();
ok(query('.jb-picker').hidden && root.classList.contains('open'), 'Esc 先返回编排，不关闭编辑器');
env.obOrbit.back();
ok(!root.classList.contains('open') && saveDialogs.length === 4, '有机界面返回棋盘自动应用，不弹保存框');
eq(table.bossBlockPlan.blocks.map(b => b.actions.length), [1,0,2], '移动动作只影响当前侧编排');
ok(!table.blockPlan && clears > 0 && !events.listeners('keydown').length, '退出释放星图和按键监听，不影响普通关');
table.bossBlockPlan.blocks[0].actions[0].ref = 'missing';
env.jobOpenBlockEditor();
ok(html().includes('动作已删除'), '缺失引用明确标出');
boss = false;
click('apply');
ok(root.classList.contains('open') && query('.jb-msg').textContent.includes('切换'), '不向切换后的棋盘写入旧草稿');
click('cancel');
env.jobOpenBlockEditor('end');
ok(html().includes('data-field="end.type"'), '棋盘收尾入口直接展开末块设置');
click('cancel');
env.jobOpenBlockEditor();
click('append');
let switched = 0;
const go = () => switched++;
env.obOrbit.navigate(go);
ok(!query('.jb-proceed').hidden && !switched, '有草稿时切换关别先询问，不直接丢弃');
click('stay');
ok(!switched && root.classList.contains('open'), '留在本页继续编辑');
env.obOrbit.navigate(go);
click('apply-sources');
ok(switched === 1 && table.blockPlan.blocks.length === 4 && !root.classList.contains('open'), '确认后应用到旧表再切换');
env.jobOpenBlockEditor();
click('append');
change('block.name', '刷新前的修改');
events.dispatchEvent({ type: 'pagehide' });
ok(table.blockPlan.blocks[4].name === '刷新前的修改' && saveDialogs.length === 4, '直接离开网页也应用有效修改，不请求写入文件');
const writes = saves.length;
events.dispatchEvent({ type: 'pagehide' });
eq(saves.length, writes, '编排已关闭时不重复写入');
done('自由链编排面板');

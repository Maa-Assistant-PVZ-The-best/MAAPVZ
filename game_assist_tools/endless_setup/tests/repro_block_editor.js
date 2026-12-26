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
    // 模型：GPT-6，思考强度：未知
    if (sel === '.jb-end span' && !html().includes('class="jb-end"')) return null;
    if (sel === '.jb-flow input:invalid') return invalidInput;
    if (sel === '[data-caption]' && !html().includes('data-caption')) return null;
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
const wait = i => [{ key: 'ga:wait', ms: (i + 1) * 100, blockRef: 'ref-' + i }];
const table = {
    slotOrder: wait(0), loopOrder: wait(1), endOrder: wait(2),
    bossSlotOrder: wait(3), bossLoopOrder: wait(4), bossEndOrder: wait(5),
    endType: 'loops', endAfterAction: 'settle'
};
const original = JSON.stringify(table), board = [], saves = [];
const unchanged = () => JSON.stringify(table) === original && !saves.length;
const saveDialogs = [];
let boss = false, organic = false, pick, clears = 0, selection;
const env = {
    console, setTimeout() {}, jobTables: [table], currentTable: 0, boardEarly: board, boardLate: [],
    jobFrontendIsOrganic: () => organic,
    obOrbit: {
        beginEdit(host, callbacks) {
            ok(host === root, '有机编排复用原舞台的编辑区');
            pick = callbacks.pick;
            this.navigate = callbacks.navigate;
            this.back = callbacks.back;
        },
        showPlan(plan, data, i, j) { selection = [i, j]; },
        endEdit() { clears++; }
    },
    jobUndoRecord() { saves.push('before'); },
    jobRenderCurrentBoard() { saves.push('board'); },
    updatePreview() { saves.push('preview'); },
    jobSaveLocal() { saves.push('saved'); },
    setStatus() {},
    addEventListener: events.addEventListener, removeEventListener: events.removeEventListener,
    document: {
        createElement: tag => mkEl(tag), getElementById: id => id === 'jobBlockEditor' ? root : null,
        querySelector: sel => sel === '.tab.active' ? { dataset: { tab: boss ? 'late' : 'early' } } : null
    }
};
env.window = env;
vm.createContext(env);
// 从面板点按、参数控件到三链草稿、身份绑定和板块写回都走真实代码。
for (const file of [
    '21-jobset-levels.js', '22-jobset-chain.js', '23-jobset-end.js', '24-jobset-fields.js',
    '27a-jobset-steps.js', '27b-jobset-stepcfg.js', '27c-jobset-chain-render.js', '27f-jobset-export.js',
    '30-jobset-generic.js', '52-jobset-actions.js', '53-jobset-blocks.js', '54-jobset-block-editor.js'
]) {
    vm.runInContext(fs.readFileSync(path.join(__dirname, '../static/js', file), 'utf8'), env, { filename: file });
}
env.jobApplyGenericActions(JSON.parse(fs.readFileSync(path.join(__dirname, '../static/data/action/generic.json'), 'utf8')));
env.jobActionTouchUI = () => false;
env.jobRenderSeqChains = () => saves.push('render');
env.jobSave = () => saveDialogs.push({ open: root.classList.contains('open'), blocks: table.blockPlan?.blocks.length || 0 });
function param(label, value) {
    if (!html().includes('jb-params') && !query('.jb-batch').innerHTML.includes('jb-params')) {
        throw Error('参数面板未展开');
    }
    const input = query('.jb-params').children.flatMap(row => row.children)
        .find(el => el.getAttribute('aria-label') === label);
    if (!input) throw Error('没有找到参数控件 ' + label);
    if (value !== undefined) {
        input.value = String(value);
        for (const listener of input.listeners('change')) listener.call(input, { target: input });
    }
    return input.value;
}
function click(jb, i, extra = {}, shiftKey = false) {
    // 模型：GPT-6，思考强度：未知
    const target = Object.assign(mkEl('button'), { dataset: { jb, ...extra }, closest(sel) {
        if (sel === '[data-jb]') return target;
        if (sel === '[data-i]' && i !== undefined) return { dataset: { i } };
        return null;
    } });
    root.dispatchEvent({ type: 'click', target, shiftKey });
    return target;
}
function drag(type, i, j, side = 'before') {
    const card = i === 'unused' ? null : mkEl('article'), chip = j === undefined ? null : mkEl('button');
    if (card) card.dataset.i = i;
    if (chip) Object.assign(chip.dataset, card ? {jb:'step', step:j} : {jb:'unused', ref:j});
    const target = mkEl('div');
    target.closest = sel => sel === 'article[data-i]' ? card : sel === '.jb-chip' && side !== 'gap' ? chip : null;
    if (side === 'gap') {
        target.classList.add('jb-chips');
        chip.getBoundingClientRect = () => ({left:95, top:0, bottom:44});
        target.querySelectorAll = () => [mkEl('button'), chip];
    }
    root.dispatchEvent({ type, target, clientX: side === 'gap' ? 80 : side === 'after' ? 60 : 5, clientY: side === 'after' ? 40 : 5,
        dataTransfer: { setData() {} }, preventDefault() {} });
    return chip || card;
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
ok(!/data-jb="(save|restore)"|应用并保存|原三链/.test(root.innerHTML) &&
    root.innerHTML.includes('关闭自动应用到草稿') && root.innerHTML.includes('保存此作业集'), '编辑器只写草稿，主界面是唯一保存入口');
eq((html().match(/<article/g) || []).length, 3, '保留旧作业实际使用的三段执行顺序');
const typeBadges = () => [...html().matchAll(/<small data-chain-type="(\w+)"/g)].map(m => m[1]);
eq(typeBadges(), ['once','loop','end'], '链头类型色与旧作业一致');
click('block', 2);
click('block-copy', 2);
click('block-up', 3);
click('mode', 2, {val:'once'});
eq(typeBadges(), ['once','loop','once','end'], '复制和重排后可单独更改类型');
click('mode', 2, {val:'end'});
click('mode', 3, {val:'loop'});
eq(typeBadges(), ['once','loop','end','loop'], '可独立标记收尾，循环按实际类型显示');
click('undo');
eq(typeBadges(), ['once','loop','end','end'], '撤销恢复收尾标记，允许多个收尾链');
click('cancel');
ok(unchanged(), '取消后不改写旧链类型');
// 模型：GPT-6，思考强度：未知
env.jobOpenBlockEditor();
click('step', 0, {step:0});
ok(!html().includes('step.freq') && !html().includes('frequency-help') && html().includes('data-field="move"'), '单次链隐藏轮次和说明，仍能跨链移动');
click('step', 1, {step:0});
ok(html().includes('data-field="step.freq" aria-label="附带动作"') && html().includes('aria-label="附带动作说明"') &&
    html().includes('aria-controls="jb-frequency-help" aria-expanded="false"') &&
    html().includes('id="jb-frequency-help" class="jb-tip" hidden') && html().includes('每执行 3 轮，就喂豆一次。'),
    '附带动作旁的问号默认收起，说明中包含喂豆示例');
const frequencyHelp = query('#jb-frequency-help');
frequencyHelp.hidden = true;
const helpButton = click('frequency-help', 1);
ok(!frequencyHelp.hidden && helpButton.getAttribute('aria-expanded') === 'true', '点问号展开附带动作说明');
root.dispatchEvent({type:'click', target:helpButton});
ok(frequencyHelp.hidden && helpButton.getAttribute('aria-expanded') === 'false' && query('[data-jb="undo"]').disabled,
    '再次点击收起说明，不占撤销记录');
change('step.freq', 'first');
ok(html().includes('<small>只在第 1 轮</small>') && !html().includes('step.every'), '只执行第一轮时直接标明，不显示轮数输入');
change('step.freq', 'every');
ok(html().includes('填 1 就是每轮都执行'), '每轮执行与填 1 的含义一致');
change('step.every', 4);
ok(query('[data-step-tip]').textContent.includes('跑不到第 4 轮，这一步不会执行'), '轮数超过循环上限时提示不会执行');
change('step.every', 2);
ok(query('[data-step-tip]').textContent.includes('第 2 轮时才执行') &&
    query('.jb-chip[aria-pressed="true"] small').textContent === '每 2 轮一次', '只列出这条链能跑到的轮次，同步更新动作角标');
change('move', 'end');
ok(!html().includes('step.freq') && !html().includes('step.every'), '移入收尾链后不显示轮次设置');
change('move', 'loop');
ok(html().includes('<small>每 2 轮一次</small>') && html().includes('第 2 轮时才执行'), '移回循环链时保留这一步的轮次');
click('block', 1);
change('block.rule', 'forever');
click('step', 1, {step:0});
change('step.every', 3);
ok(query('[data-step-tip]').textContent.includes('第 3、6、9… 轮'), '一直循环时展示前三个执行轮次');
click('cancel');
ok(unchanged(), '取消后不修改作业');
env.jobOpenBlockEditor();
ok(root.innerHTML.includes('种植顺序') && root.innerHTML.includes('data-jb="multi"') &&
    !root.innerHTML.includes('data-jb="sources"'), '种植顺序提供多选，无单独的动作来源入口');
click('append');
change('block.name', '不保存');
click('step', 0, {step: 0});
ok(!/所属链|原链|data-field="chain"/.test(html()), '调参不需要再选存储位置');
ok(html().includes('jb-params') && html().includes('data-jb="wait"') && html().includes('data-jb="step-down"'),
    '点动作在原位展示参数、插入等待和排序控件');
param('等待时长', 654);
ok(root.classList.contains('open') && html().includes('不保存') && query('[data-caption]').textContent.includes('654'),
    '调参同步动作标题并保留新建板块');
click('wait');
eq([param('等待时长'), table.slotOrder.length, saves], [1000, 1, []], '插入等待后立即编辑新步骤，仍在本页草稿中');
click('undo');
eq(param('等待时长'), 654, '先撤销插入等待，保留此前调参');
click('undo');
eq(param('等待时长'), 100, '继续撤销参数恢复原值');
click('redo');
eq(param('等待时长'), 654, '重做后同一动作恢复调参值');
drag('dragstart', 0, 0);
drag('drop', 3);
ok(html().split('data-i="3"')[1].includes('data-ref="ref-0"') && !html().includes('jb-detail'),
    '跨板块拖动已展开的动作，松手后收起设置');
click('step', 3, {step: 0});
eq(param('等待时长'), 654, '拖动后第一次单击即可编辑同一步，参数保留');
click('cancel');
ok(unchanged(), '取消同时放弃编排和参数，不占撤销栈');
env.jobOpenBlockEditor();
click('apply');
ok(unchanged() && !saveDialogs.length, '未修改时仅应用直接退出，不写回、不请求保存');
env.jobOpenBlockEditor();
click('back');
ok(unchanged() && !saveDialogs.length, '直接关闭不改写已有作业');
env.jobOpenBlockEditor();
click('block', 0);
click('mode', 0, {val: 'loop'});
click('mode', 0, {val: 'once'});
click('save');
ok(root.classList.contains('open') && !saveDialogs.length, '旧保存指令不触发写盘或关闭');
click('apply');
ok(unchanged(), '旧作业改回原值后不启用自由链');
eq(saveDialogs, [], '完成不打开命名框');
env.jobOpenBlockEditor();
click('step', 1, {step: 0});
click('step-del', 1);
ok(html().includes('没有可执行的动作，将跳过本链'), '普通空块标为跳过');
click('block', 1);
change('block.rule', 'wave');
// 模型：GPT-6，思考强度：未知
ok(html().includes('仍会等到最后一波出现'), '空的末波循环仍然等待信号');
click('mode', 1, {val:'skip'});
ok(!html().includes('仍会等到最后一波出现'), '主动跳过的末波块不再等待');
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
ok(unchanged(), '重排、复制、删除、局部撤销均留在草稿');
click('apply');
ok(!root.classList.contains('open'), '应用后退出编辑器');
eq(saves, ['before','render','board','preview','saved'], '应用一次，改前留快照，重绘后保存');
const plan = table.blockPlan, edited = plan.blocks[2];
table.endOrder.push({key:'ga:speed', blockRef:'old-speed'});
env.jobOpenBlockEditor();
ok(query('.jb-source-hint').textContent.includes('「加速」未编排') && html().includes('data-jb="unused"'),
    '未编排的加速直接出现在顺序页');
ok(/data-jb="unused"\s+draggable="true"/.test(html()), '未编排动作允许直接拖动');
drag('dragstart', 'unused', 'old-speed');
drag('dragend', 'unused', 'old-speed');
drag('drop', 2, 0);
ok(html().includes('jb-unused') && query('[data-jb="undo"]').disabled, '取消拖动不改变顺序或撤销历史');
drag('dragstart', 'unused', 'old-speed');
drag('drop', 2, 0, 'after');
ok(!html().includes('jb-unused') && !html().includes('jb-detail'), '松手后移出未编排区，不展开设置');
eq(html().split('data-i="2"')[1].split('</article>')[0].match(/data-ref="[^"]+"/g),
    ['data-ref="ref-0"', 'data-ref="old-speed"', 'data-ref="ref-2"'], '拖到动作右侧插入两步之间');
click('undo');
ok(html().includes('jb-unused') && !html().includes('jb-detail'), '一步撤销拖入，恢复未编排动作');
drag('dragstart', 'unused', 'old-speed');
const gapMark = drag('dragenter', 2, 1, 'gap');
ok(gapMark.classList.contains('jb-drop-before') && html().includes('jb-unused'), '进入箭头区域仅标出插入位置');
drag('drop', 2, 1, 'gap');
ok(/data-ref="old-speed"[^>]*data-step="1"/.test(html()) && !html().includes('jb-unused'),
    '拖到两步间的箭头时插入中间');
click('undo');
click('unused', undefined, {ref:'old-speed'});
ok(html().includes('data-field="assign"') && html().includes('jb-params'), '未编排动作也能直接调参并选择执行板块');
param('连击次数', 4);
drag('dragstart', 'unused', 'old-speed');
drag('drop', 0, 0);
click('step', 0, {step: 0});
eq(param('连击次数'), 4, '调参后拖到第一步前，保留参数');
click('undo');
change('assign', 'once');
ok(!html().includes('jb-unused') && param('连击次数') === 4, '加入板块后保留已调参数并移出未编排区域');
click('undo');
ok(html().includes('jb-unused') && param('连击次数') === 4, '撤销加入时动作回到未编排区，保留调参');
click('add-step', 0);
ok(query('.jb-list').innerHTML.includes('加速 ×4 · 未编排'), '从板块添加动作也能分辨尚未编排的动作');
click('pick', undefined, {pos:3});
click('add-picked');
ok(!query('.jb-source-hint').textContent.includes('未编排'), '加入执行板块后立即清除未编排提示');
click('cancel');
ok(!table.endOrder[1].times && table.blockPlan === plan, '取消时未编排动作也不写回');
table.endOrder.pop();
env.jobOpenBlockEditor();
click('apply');
ok(table.blockPlan === plan && saves.length === 5 && !saveDialogs.length, '未修改时保留对象与撤销历史');
eq([plan.blocks.length, edited.name, edited.count, edited.rule, edited.gap, edited.seconds, edited.clock, edited.cut],
    [4, '补种 <后排>', 5, 'any', 0.5, 3.25, 'global', 'action'], '保存时间与循环退出策略');
eq(edited.actions.map(a => [a.ref, a.freq, a.every]), [['ref-0','all',1],['ref-2','every',2]], '动作跨原链组合、重排及频率');
eq([plan.end.before, plan.end.type, plan.end.to], [1.5,'jump',edited.id], '收尾跳转指向板块身份');
env.jobOpenBlockEditor();
click('step', 2, {step: 0});
ok(html().includes('参数同步到 2 处'), '重复引用的动作提示所有使用位置都会同步调参');
param('等待时长', 801);
click('step', 0, {step: 0});
eq([param('等待时长'), table.slotOrder[0].ms], [801, 100], '另一板块引用同步更新，原表尚未写入');
click('remove-source');
ok(!query('.jb-confirm').hidden, '删除原动作前先询问');
click('confirm-remove');
ok(!html().includes('data-ref="ref-0"') && table.slotOrder.length === 1, '删除原动作只从草稿移除所有引用');
click('undo');
eq([param('等待时长'), (html().match(/data-ref="ref-0"/g) || []).length], [801, 2],
    '一次撤销同时恢复参数及全部引用');
click('cancel');
env.jobOpenBlockEditor();
click('block', 2);
click('block-del', 2);
click('back');
ok(root.classList.contains('open') && table.blockPlan === plan, '关闭时也校验跳转目标并保留未完成的编辑');
click('apply');
ok(root.classList.contains('open') && query('.jb-msg').textContent.includes('目标链条'), '删除跳转目标后要求重新选择');
eq(saveDialogs.length, 0, '无效跳转目标不会请求保存');
click('cancel');
ok(table.blockPlan === plan, '取消保留已有配置');
env.jobOpenBlockEditor();
click('restore');
click('apply');
ok(table.blockPlan === plan && !saveDialogs.length, '过时的恢复指令不会覆盖现有链条');
// 模拟打开另一份未编辑过的旧版作业。
env.jobSetBlockPlan(table, false, null, board);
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
eq(saves.slice(previousWrites), ['before','render','board','preview','saved'], '关闭和仅应用共用一次写回和撤销记录');
root.dispatchEvent({ type: 'change', target: Object.assign(mkEl('input'), {dataset: {field: 'block.name'}}) });
env.jobOpenBlockEditor();
click('append');
root.dispatchEvent({ type: 'click', target: root });
ok(table.blockPlan.blocks.length === 5 && !root.classList.contains('open'), '经典版点击遮罩应用后关闭');
env.jobOpenBlockEditor();
esc();
ok(table.blockPlan.blocks.length === 5 && !root.classList.contains('open') && !saveDialogs.length, 'Esc 不改变链条数量或打开保存框');
env.jobSetBlockPlan(table, false, null, board);
const beforeParams = saves.length;
env.jobOpenBlockEditor();
click('step', 0, {step: 0});
param('等待时长', 225);
click('wait');
param('等待时长', 345);
click('apply');
eq(table.slotOrder.map(st => st.ms), [225, 345], '旧作业可以直接调整本步参数和新插入的等待');
eq(table.blockPlan.blocks[0].actions.map(a => a.ref), table.slotOrder.map(st => st.blockRef), '插入等待时使用统一的链条位置和稳定引用');
eq(saves.slice(beforeParams), ['before','render','board','preview','saved'], '多次原链改动共用一次写回和撤销记录');

boss = organic = true;
env.jobOpenBlockEditor();
eq(selection, [-1, -1], '有机进入编排直接展示完整星图，不需要单独开启');
pick(1, -1);
ok(html().includes('block.rule') && !html().includes('value="wave"'), '星图定位 Boss 板块，退出条件无末波选项');
pick(1, 0);
ok(html().includes('step.freq'), '星图定位动作');
eq([selection, clears], [[1, 0], 0], '星图同步动作选择并复用同一个渲染器');
param('等待时长', 555);
change('move', 'end');
eq(param('等待时长'), 555, '在设置中用下拉框移动，仍可继续调参');
click('add-step', 0);
esc();
ok(query('.jb-picker').hidden && root.classList.contains('open'), 'Esc 先返回编排，不关闭编辑器');
env.obOrbit.back();
ok(!root.classList.contains('open') && !saveDialogs.length, '有机界面返回棋盘自动应用，不弹保存框');
eq(table.bossBlockPlan.blocks.map(b => b.actions.length), [1,0,2], '移动动作只影响当前侧编排');
eq([table.bossLoopOrder[0].ms, table.loopOrder[0].ms], [555, 200], '星图选中的 Boss 动作调参并跨块后，参数只写入对应原链');
ok(table.blockPlan.blocks.length === 3 && clears > 0 && !events.listeners('keydown').length, '退出释放星图和按键监听，不影响普通关');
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
click('step', 0, {step: 0});
param('等待时长', 450);
let switched = 0;
const go = () => { switched++; boss = true; };
env.obOrbit.navigate(go);
ok(!query('.jb-proceed').hidden && !switched && table.slotOrder[0].ms === 225, '只改参数时切换关别也会先询问');
click('stay');
ok(!switched && root.classList.contains('open') && param('等待时长') === 450, '留在本页保留已调参数');
click('append');
env.obOrbit.navigate(go);
click('apply-switch');
ok(switched === 1 && table.blockPlan.blocks.length === 4 && !root.classList.contains('open'), '确认后应用到旧表再切换');
eq([table.slotOrder[0].ms, table.bossSlotOrder[0].ms], [450, 400], '普通关调参和编排一起写回，Boss 侧不变');
boss = false;
env.jobOpenBlockEditor();
click('append');
change('block.name', '刷新前的修改');
events.dispatchEvent({ type: 'pagehide' });
ok(table.blockPlan.blocks[4].name === '刷新前的修改' && !saveDialogs.length, '直接离开网页也应用有效修改，不请求写入文件');
const writes = saves.length;
events.dispatchEvent({ type: 'pagehide' });
eq(saves.length, writes, '编排已关闭时不重复写入');

// 相邻的两个同名动作与一个等待，验证选择按执行位置、参数按动作身份写回。
const grouped = { slotOrder: [{key:'ga:speed'}, {key:'ga:speed', times:3}, ...wait(2)] };
env.currentTable = env.jobTables.push(grouped) - 1;
organic = false;
env.jobOpenBlockEditor();
eq((html().match(/<article/g) || []).length, 1, '只有一条有动作的链时不显示固定空链');
click('append');
click('append');
click('fold');
const chipRefs = () => html().match(/data-ref="[^"]+"/g);
const [first, second, third] = chipRefs();
drag('dragstart', 0, 0);
drag('drop', 0);
eq(chipRefs(), [second, third, first], '同板块内拖动只移动指定的同名动作');
ok(!html().includes('jb-detail'), '同板块拖到末尾不展开设置');
click('step', 0, {step: 2});
eq(param('连击次数'), 1, '重新点选拖到末尾的动作可展开设置');
click('step', 0, {step: 0}, true);
ok(query('.jb-batch').innerHTML.includes('已选 3 步') && !html().includes('jb-detail'),
    '从已展开的动作 Shift 反向连选首尾及中间动作，收起单步设置');
click('undo');
click('step', 0, {step: 0}, true);
ok(query('.jb-batch').innerHTML.includes('已选 1 步') && !html().includes('jb-detail'),
    '按住 Shift 点第一项直接进入多选');
click('step', 0, {step: 1}, true);
drag('dragstart', 0, 1);
drag('drop', 0);
eq(chipRefs(), [third, first, second], 'Shift 连选后可以整组拖动，组内顺序不变');
ok(query('.jb-batch').innerHTML.includes('已选 2 步') && !html().includes('jb-detail'),
    '松手后保留多选且不展开单步设置');
click('undo');
eq(chipRefs(), [first, second, third], '一次撤销恢复整组拖动前的顺序');
click('multi');
ok(query('.jb-batch').hidden, 'Shift 进入的多选可用工具栏退出');
click('multi');
ok(!query('.jb-batch').hidden && html().includes('data-jb="select-all"'), '多选在当前页展示批量工具栏');
click('select-all', 0);
ok(query('.jb-batch').innerHTML.includes('已选 3 步'), '全选本块包含等待');
click('params');
eq(param('连击次数'), '', '原有次数不同时批量输入框留空');
param('连击次数', 7);
click('undo');
eq(param('连击次数'), '', '一次撤销恢复各自原值并保留选择');
click('redo');
eq(param('连击次数'), 7, '重做后两项恢复相同次数');
click('step', 0, {step: 2});
click('group');
eq((html().match(/· 无间隔/g) || []).length, 2, '点掉等待后只将连续的两个加速设为无间隔组');
drag('dragstart', 0, 1);
drag('drop', 2);
ok((html().split('data-i="2"')[1].match(/· 无间隔/g) || []).length === 2,
    '拖动已选成员时整组进入目标板块');
click('undo');
change('batch-move', 'block-2');
ok(query('.jb-batch').innerHTML.includes('已选 2 步') && !grouped.blockPlan && saves.length === writes,
    '跨板块移动保留选择，尚未写回原表');
click('multi');
ok(query('.jb-batch').hidden && root.classList.contains('open'), '退出多选后仍可在本页调参');
click('apply');
eq(grouped.slotOrder.map(st => [st.times, !!st.noint, st.ms]), [[7,false,undefined],[7,false,undefined],[undefined,false,300]],
    '批量调参只写入两个加速，无间隔组跟随执行位置');
eq(env.jobExportChains(grouped, board, false).chain_blocks.blocks[1].actions.map(a => a.noint), [true,true],
    '整组拖动后，执行链保留无间隔参数');
const speedRefs = grouped.slotOrder.slice(0, 2).map(st => st.blockRef);
ok(speedRefs.every(Boolean) && speedRefs[0] !== speedRefs[1], '两个同名动作分配独立引用');
eq(grouped.blockPlan.blocks.map(b => b.actions.map(a => a.ref)),
    [['ref-2'], speedRefs, []], '按原顺序移动同名动作，引用各自的原步骤');
eq(saves.slice(writes), ['before','render','board','preview','saved'], '多选改参数和改顺序只产生一条撤销记录');

grouped.slotOrder.push({key:'ga:wait', ms:432});
env.jobOpenBlockEditor();
const newRef = html().match(/data-ref="([^"]+)" data-jb="unused"/)[1];
drag('dragstart', 'unused', newRef);
drag('drop', 2);
click('undo');
click('redo');
ok(!html().includes('jb-unused') && !html().includes('jb-detail'), '重做拖入空板块，保持设置收起');
click('apply');
eq(grouped.blockPlan.blocks[2].actions, [{ref:newRef, freq:'all', every:1}], '拖入空板块后保存唯一的执行位置');
eq(grouped.slotOrder[3].blockRef, newRef, '首次编排的动作与原链正确关联');
env.jobOpenBlockEditor();
click('step', 2, {step: 0});
eq(param('等待时长'), 432, '重新打开后仍能调节拖入的动作');
click('cancel');

// 来源字段不同的两个动作在实际执行链中相邻，另一条链复用其中一个。
const combined = {
    slotOrder: [{key:'ga:speed',blockRef:'a'}], loopOrder: [{key:'ga:speed',blockRef:'b'}],
    blockPlan: {version:1, blocks:[
        {id:'first',name:'开场',actions:[{ref:'a'},{ref:'b'}]},
        {id:'again',name:'补种',actions:[{ref:'b'}]}
    ]}
};
env.currentTable = env.jobTables.push(combined) - 1;
env.jobOpenBlockEditor();
click('step', 0, {step:0}, true);
click('step', 0, {step:1}, true);
click('group');
eq((html().match(/· 无间隔/g) || []).length, 2, '无间隔组按实际相邻位置创建，另一条链的复用不受影响');
click('apply');
eq(env.jobExportChains(combined, board, false).chain_blocks.blocks.map(b => b.actions.map(a => !!a.noint)),
    [[true,true],[false]], '不同存储位置的动作按当前执行链导出无间隔组');
env.jobOpenBlockEditor();
click('step', 0, {step:1}, true);
click('group');
ok(!html().includes('· 无间隔'), '重开后可从任一组员解散该组');
click('cancel');

// 模型：GPT-6，思考强度：未知
// 从真实编辑入口切换类型、移动末链，再读回两侧的执行数据。
const tail = { slotOrder: wait(0), bossSlotOrder: wait(1) };
env.currentTable = env.jobTables.push(tail) - 1;
const boardLink = mkEl('button'), endPanel = mkEl('div');
const getElement = env.document.getElementById;
env.document.getElementById = id => id === 'earlyBlockEnd' ? boardLink : id === 'earlyEndParams' ? endPanel : getElement(id);
const endsHere = () => html().includes('data-jb="end"');
const selectedRule = () => html().match(/data-field="block.rule"[^>]*>.*?<option value="(\w+)" selected>/)?.[1];
for (boss of [false, true]) {
    const side = boss ? 'Boss' : '普通关';
    const exported = () => env.jobExportChains(tail, boss ? env.boardLate : board, boss).chain_blocks;
    env.jobOpenBlockEditor();
    // 模型：GPT-6，思考强度：未知
    const defaultType = boss ? 'once' : 'end';
    eq(typeBadges(), [defaultType], side + ' 初始只有一条链，只有普通关自动收尾');
    if (boss) ok(html().includes('链条结束后') && !html().includes('收尾处理'), 'Boss 默认显示链条结束后的去向');
    click('append');
    eq(typeBadges(), ['once',defaultType], side + ' 追加单次链时按关别决定末链类型');
    click('block-del', 1);
    click('block', 0);
    click('mode', 0, {val:'loop'});
    eq([selectedRule(), endsHere(), html().includes('value="wave"')], ['forever',false,!boss],
        side + ' 末尾循环默认一直循环，隐藏无效收尾，只有普通关支持最后一波');
    change('block.gap', 0.25);
    change('end.before', 1.5);
    click('apply');
    const exec = exported();
    eq([exec.blocks[0].rule, exec.blocks[0].gap, exec.end.before, 'autoRule' in exec.blocks[0]],
        ['forever',0.25,1.5,false], side + ' 导出持续循环和开始前等待，不带编辑标记');
    ok(boardLink.textContent.includes('一直循环') && !boardLink.textContent.includes('等待结算'),
        side + ' 棋盘显示实际的末链行为');
    env.jobOpenBlockEditor('end');
    eq(selectedRule(), 'forever', side + ' 从棋盘进入末链可直接改结束条件');
    click('append');
    ok(html().includes('3 轮') && endsHere(), side + ' 保存后再追加链条，原默认循环改为 3 轮');
    click('block-up', 1);
    eq([typeBadges(), endsHere()], [['once','loop'],false], side + ' 循环移回末尾恢复一直循环');
    click('undo');
    click('undo');
    eq(selectedRule(), 'forever', side + ' 撤销调序和追加后恢复末尾循环');
    change('block.rule', 'count');
    ok(endsHere() && html().includes('跑完 3 轮后'), side + ' 主动选择固定轮数后可以收尾');
    change('block.count', 0);
    ok(query('[data-hint]').textContent.includes('轮数为 0，执行时跳过本链'), side + ' 零轮明确提示跳过');
    click('undo');
    click('mode', 0, {val:'once'});
    eq(typeBadges(), ['once'], side + ' 手选单次可以取消末尾的红色标记');
    click('mode', 0, {val:'loop'});
    eq(selectedRule(), 'count', side + ' 切回循环保留手选条件，即使正好是 3 轮');
    change('block.rule', 'any');
    ok(html().includes('满足其中一个就'), side + ' 轮数与时间任一满足时说明何时收尾');
    change('block.rule', 'all');
    ok(html().includes('至少跑完 3 轮') && html().includes('并且计时达到'), side + ' 轮数与时间都满足才结束');
    change('block.rule', 'time');
    click('append');
    click('block-del', 1);
    click('apply');
    eq(exported().blocks[0].rule, 'time', side + ' 删除后续链条也不会覆盖已选时间条件');
    env.jobOpenBlockEditor();
    click('block', 0);
    change('block.rule', 'forever');
    click('step', 0, {step:0});
    click('step-del', 0);
    ok(endsHere() && html().includes('将跳过本链'), side + ' 一直循环但动作已删空时仍能配置收尾');
    click('cancel');
    if (boss) {
        env.jobOpenBlockEditor();
        click('append');
        click('mode', 1, {val:'end'});
        ok(html().includes('Boss 关无法识别最后一波'), '手选 Boss 收尾时说明按顺序执行');
        click('add-step', 1);
        click('pick', undefined, {pos:0});
        click('add-picked');
        click('apply');
        eq(exported().blocks.map(b => [b.loop,b.rule,b.actions.length]), [[true,'time',1],[false,'count',1]],
            '手动收尾接在限时循环后执行一次，不依赖最后一波');
        env.jobOpenBlockEditor();
        eq(typeBadges(), ['loop','end'], '重新打开 Boss 作业仍保留手动添加的收尾链');
        click('cancel');
    }
}
boss = false;
env.document.getElementById = getElement;

const legacy = { slotOrder: ['wait', {key:'ga:wait'}, {key:'ga:wait',ms:0}] };
env.currentTable = env.jobTables.push(legacy) - 1;
env.jobOpenBlockEditor();
for (const [step, ms] of [1000, 1000, 1].entries()) {
    click('step', 0, {step});
    eq(param('等待时长'), ms, '旧等待显示正确的毫秒数');
}
click('back');
eq(legacy.slotOrder, ['wait', {key:'ga:wait'}, {key:'ga:wait',ms:0}], '查看旧动作不回填参数');
env.jobOpenBlockEditor();
click('append');
click('add-step', 1);
ok(query('.jb-picker').innerHTML.includes('data-val="bean"'), '可在板块内直接新建捡豆');
drag('dragstart', 0, 0);
drag('drop', 1);
ok(!query('.jb-picker').hidden && !html().includes('jb-detail'), '选动作时不会拖动底层步骤');
click('new', undefined, { val: 'bean' });
eq(param('滑动时长'), 300, '新建动作直接展开参数并沿用动作定义的默认值');
param('滑动时长', 0);
click('apply');
const bean = env.jobExportChains(legacy, board, false).chain_blocks.blocks[1].actions[0];
ok(bean.key === 'ga:bean' && bean.ms === 0, '新建通用动作直接写入指定链，保留零时长');

// 同一格两株同名植物、相同时长的两个等待，各只有后一个已编排。
env.plantCache = [];
env.jobSaveCurrentBoard = () => saves.push('grid');
board.push([[1, 2].map(seq => ({
    id:'card1', label:'向日葵', plant:{name:'向日葵'}, seq, mode:'once', blockRef:'sun-' + seq
}))]);
const pending = {
    slots: {1:'向日葵'}, waitAfter: {'once|card1|0,0|1':2, 'once|card1|0,0|2':3},
    slotOrder: [{key:'card1', from:0, to:null}, ...['free','used'].map(blockRef => ({key:'ga:wait', ms:500, blockRef}))]
};
env.currentTable = env.jobTables.push(pending) - 1;
pending.blockPlan = env.jobBlockPlan(pending, board, false);
pending.blockPlan.blocks[0].actions = pending.blockPlan.blocks[0].actions.filter(a => ['sun-2','used'].includes(a.ref));
const beforeDelete = JSON.stringify([pending, board, saves]);
env.jobOpenBlockEditor();
eq((html().match(/data-jb="delete-unused"/g) || []).length, 2, '只为未编排动作提供直接删除按钮');
click('delete-unused', undefined, {ref:'used'});
ok(query('[data-jb="undo"]').disabled, '不允许从未编排入口删除已使用的动作');
query('.jb-scroll').scrollTop = 12;
click('delete-unused', undefined, {ref:'sun-1'});
ok(!html().includes('data-ref="sun-1"') && html().includes('data-ref="sun-2"') &&
    !html().includes('jb-detail') && query('.jb-msg').textContent.includes('棋盘'), '单击仅删除指定落点，不展开设置');
query('.jb-scroll').scrollTop = 46;
click('undo');
ok(html().includes('data-ref="sun-1"'), '撤销直接删除可恢复未编排落点');
eq(query('.jb-scroll').scrollTop, 12, '撤销删除回到未编排区原位置');
click('redo');
eq(query('.jb-scroll').scrollTop, 46, '重做删除恢复滚动位置');
click('cancel');
ok(JSON.stringify([pending, board, saves]) === beforeDelete, '取消不改棋盘、原链或本地保存记录');
env.jobOpenBlockEditor();
click('unused', undefined, {ref:'free'});
param('等待时长', 600);
click('delete-unused', undefined, {ref:'sun-1'});
eq(param('等待时长'), 600, '删除其他未编排动作保留当前调参面板');
click('delete-unused', undefined, {ref:'free'});
ok(!html().includes('jb-unused') && !html().includes('jb-detail'), '删除正在编辑的最后一个未编排动作时收起面板和未编排区');
click('undo');
eq(param('等待时长'), 600, '撤销直接删除时恢复参数');
click('redo');
click('apply');
eq(board[0][0].map(p => p.seq), [2], '应用后只保留已编排的同格植物');
eq(pending.waitAfter, {'once|card1|0,0|2':3}, '只清理被删落点的等待');
eq(env.jobBlockCatalog(pending, board, false).map(e => e.ref), ['sun-2','used'], '应用后原链和棋盘只保留指定动作');
eq(pending.blockPlan.blocks[0].actions.map(a => a.ref), ['sun-2','used'], '直接删除不改变执行顺序');
done('种植顺序编辑器');

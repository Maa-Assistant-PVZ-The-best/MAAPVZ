// 自定义动作的插入、步骤编辑、跨链导出与坐标加载。运行 node tests/repro_custom.js
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const H = require('./harness');
const root = path.join(__dirname, '..', 'static');
const coords = { A: [1, 2], B: [3, 4], C: [5, 6] };
const read = file => fs.readFileSync(path.join(root, file), 'utf8');

function setup() {
    const reg = {};
    const doc = {
        getElementById: id => reg[id] || null,
        querySelector: sel => sel === '.tab.active' ? { dataset: { tab: 'late' } } : null,
        createTextNode: textContent => ({ textContent }),
        addEventListener() {},
        createElement(tag) {
            const el = H.mkEl(tag, reg);
            if (tag === 'select') {
                // 原生 select 会默认选择第一项。
                const append = el.appendChild;
                el.appendChild = function (option) {
                    if (!this.children.length) this.value = option.value;
                    return append(option);
                };
            }
            return el;
        },
    };
    ['cpFields', 'cpOk', 'cpTypes', 'cpChain', 'customPicker', 'genActions', 'genActionsBoss']
        .forEach(id => { doc.createElement('div').id = id; });
    const sb = vm.createContext({
        console, document: doc, addEventListener() {}, setTimeout() {},
        MutationObserver: function () { this.observe = function () {}; },
        jobTables: [{}], currentTable: 0, boardEarly: [], boardLate: [],
        jobRenderSeqChains() {}, jobRenderCurrentBoard() {}, renderAllBoards() {},
        jobSaveLocal() { sb.jobUndoRecord(); }, jobSaveCurrentBoard() {}, setStatus() {},
    });
    sb.window = sb;
    const run = src => vm.runInContext(src, sb);
    for (const file of ['04-cards', '21-jobset-levels', '22-jobset-chain', '23-jobset-end', '24-jobset-fields',
        '27a-jobset-steps', '27b-jobset-stepcfg', '27f-jobset-export', '30-jobset-generic', '33-jobset-custom',
        '52-jobset-actions', '53-jobset-blocks']) {
        vm.runInContext(read('js/' + file + '.js'), sb, { filename: file + '.js' });
    }
    sb.jobApplyGenericActions(JSON.parse(read('data/action/generic.json')));
    return { sb, reg, run };
}

const click = b => b.dispatchEvent({ type: 'click' });
const button = (row, label) => row.children.find(b => b.textContent === label);
function change(input, value) {
    input.value = value;
    input.dispatchEvent({ type: 'change' });
}

async function test() {
    const { sb, reg, run } = setup();
    const box = reg.cpFields;
    const host = sb.document.createElement('div');
    const row = role => box._rows.find(r => r.role === role).row;

    console.log('1. 请求失败和空坐标表停在重试按钮，旧请求不覆盖新界面');
    let requests = 0;
    sb.fetch = async () => {
        requests++;
        if (requests === 1) throw new Error('offline');
        return { ok: true, json: async () => ({ coords: requests === 2 ? {} : coords }) };
    };
    await sb.jobRenderCustomCfgInto(host, { act: 'click' }, () => {});
    H.ok(!!button(host, '重新加载') && requests === 1, '断网时不循环请求');
    click(button(host, '重新加载'));
    await sb.jobFetchCoords();
    H.ok(!!button(host, '重新加载') && requests === 2, '空表可以再次重试');
    click(button(host, '重新加载'));
    await sb.jobFetchCoords();
    H.ok(!!button(host.children[0], '多指') && requests === 3, '重试成功进入参数编辑器');

    run('_jobCoordsCache = null');
    let resolve;
    sb.fetch = () => new Promise(done => { resolve = done; });
    sb.jobOpenCustomPicker();
    H.ok(reg.cpOk.disabled && !box._rows.length, '正在请求时不能提交');
    const pending = sb.jobRenderCustomCfgInto(host, { act: 'click' }, () => {});
    sb.jobCloseCustomPicker();
    host.innerHTML = '';
    const replacement = host.appendChild(H.mkEl('div'));
    resolve({ ok: true, json: async () => ({ coords }) });
    await pending;
    H.ok(box.children.length === 0 && host.children[0] === replacement, '关闭或切换设置后，旧回调不重绘');

    console.log('2. 新建多指动作，切换手指数和插入 Boss 执行链');
    sb.jobOpenCustomPicker();
    click(button(reg.cpTypes, '多指'));
    row('pair0a')._sel.value = 'B';
    row('pair1b')._sel.value = 'C';
    row('ms')._inp.value = '0';
    click(button(box.children[1], '＋'));
    H.eq(sb._cpBuildSeg().pairs, [['B', 'A'], ['A', 'C'], ['A', 'A']], '加指保留已选的坐标对');
    row('pair2b')._sel.value = '';
    H.eq(sb._cpBuildSeg(), null, '第三指缺终点时拒绝插入');
    click(button(box.children[1], '−'));
    H.eq(sb._cpBuildSeg().ms, 0, '减指后仍为瞬滑');
    sb.document.createElement('label').appendChild(sb.document.createElement('select')).id = 'cpBlock';
    sb.jobRenderCustomTarget();
    sb.jobConfirmCustomPicker();
    const t = sb.jobTables[0];
    H.ok(!reg.cpOk.disabled && t.bossSlotOrder.length === 1 && t.bossBlockPlan.blocks.length === 1, '新建自定义动作直接加入 Boss 执行链');
    H.eq(t.bossSlotOrder[0].dslPick, 'act', '自定义动作也保存 DSL 规格');
    H.eq(sb.jobExportChains(t, sb.boardLate, true).chain_blocks.blocks[0].actions[0].action, 'custom', '自定义动作进入选择的执行位置');
    // 构造兼容旧文件的存储，继续验证旧数据编辑、跨链和撤销。
    sb.jobSetBlockPlan(t, true, null, sb.boardLate);
    t.bossEndOrder = t.bossSlotOrder;
    t.bossSlotOrder = [];
    sb.jobUndoReset();

    console.log('3. 步骤连续编辑、跨链并导出');
    const step = sb.jobResolveSteps(t, 'end', sb.boardLate)[0];
    sb.step = step;
    run("_stepCfgCtx = { which: 'end', st: step }");
    sb.jobRenderCustomCfgInto(host, step, patch => sb.jobStepCfgSave(patch, ['act', 'from', 'to', 'pairs', 'ms']));
    const fields = host.children[1];
    const inputs = () => fields.children.filter(r => r._sel).map(r => r._sel);
    const duration = () => fields.children.find(r => r._inp)._inp;
    H.ok(!!button(fields.children[1], '2 指'), '显示当前手指数');
    change(inputs()[0], 'C');
    change(duration(), '125');
    click(button(fields.children[1], '＋'));
    H.eq(t.bossEndOrder[0].pairs, [['C', 'A'], ['A', 'C'], ['A', 'A']], '编辑后加指不回滚刚选的坐标');
    H.eq(t.bossEndOrder[0].ms, 125, '编辑后加指不回滚刚改的时长');
    change(inputs()[5], '');
    H.eq(t.bossEndOrder[0].pairs.length, 3, '编辑中缺一指不能覆盖原动作');
    click(button(fields.children[1], '−'));
    const drag = { which: 'end', kind: 'step', step: sb.jobResolveSteps(t, 'end', sb.boardLate)[0] };
    H.ok(sb.jobMoveStepsToChain(t, sb.boardLate, drag, 'once', null, false), '收尾链移入单次链');
    const out = sb.jobBuildChain(t, sb.boardLate, 'once', true)[0];
    H.eq([out.action, out.ms, out.pairs], ['custom', 125, [['C', 'A'], ['A', 'C']]], '导出保留多指动作和时长');
    H.ok(out.dslPick === 'act' && !!out.dslTemplate.swipe, '跨链导出保留 DSL 快照');
    H.ok(!sb.jobMoveStepsToChain(t, sb.boardLate, drag, 'once', null, false), '过期的拖动不能再次插入同一个动作');
    H.eq(t.bossSlotOrder.length, 1, '目标链里只有一份');
    sb.undoBoard();
    H.eq(t.bossEndOrder.length, 1, '撤销一次回到拖动前的收尾链');
    sb.redoBoard();
    H.eq(sb.jobBuildChain(t, sb.boardLate, 'once', true), [out], '重做后导出仍与首次移动一致');

    let edited;
    sb.jobRenderCustomCfgInto(host, { act: 'hold', from: '旧坐标', ms: 800 }, patch => { edited = patch; });
    change(host.children[1].children.find(r => r._inp)._inp, '0');
    H.eq([edited.from, edited.ms], ['旧坐标', 0], '旧坐标缺失时调参不替换为第一项');

    console.log('4. 旧动作缺少时长时，显示、编辑和导出与运行端一致');
    for (const act of ['hold', 'swipe', 'multi']) {
        const old = { key: 'ga:custom', ga: 'custom', act, from: 'A', to: 'B', pairs: [['A', 'B'], ['B', 'C']] };
        t.bossSlotOrder = [old];
        sb.jobRenderCustomCfgInto(host, old, patch => { edited = patch; });
        const oldFields = host.children[1].children;
        change(oldFields.find(r => r._sel)._sel, 'C');
        H.ok(sb.jobCustomSummary(old).includes('·600ms'), act + ' 摘要显示运行时缺省时长');
        H.eq([oldFields.find(r => r._inp)._inp.value, edited.ms, sb.jobBuildChain(t, sb.boardLate, 'once', true)[0].ms],
            ['600', 600, 600], act + ' 仅改坐标不改变原有时长');
    }

    console.log('5. 同坐标但不同连击间隔的自定义动作换位');
    const c = { key: 'ga:custom', ga: 'custom', act: 'click', from: 'A', times: 2 };
    t.bossSlotOrder = [{ ...c, comboMs: 30 }, { ...c, comboMs: 60 }];
    const [first, second] = sb.jobResolveSteps(t, 'once', sb.boardLate);
    const pick = sb.jobBuildPickBox('once', first);
    pick.checked = true;
    pick.dispatchEvent({ type: 'change', stopPropagation() {} });
    sb.jobApplyDrop({ which: 'once', kind: 'step', step: first },
        { which: 'once', step: second, after: true, t, board: sb.boardLate });
    H.eq(sb.jobSelectedInOrder('once', sb.boardLate).map(s => s.comboMs), [30], '拖动后的勾选跟随原动作');

    console.log('6. 开关定时点波同步执行规则，越界保留原值并提示');
    const panel = sb.document.createElement('div');
    panel.id = 'scParamsBody';
    t.bossSlotOrder = [{ key: 'ga:wave', dsl: 'click:下一波' }];
    sb.step = sb.jobResolveSteps(t, 'once', sb.boardLate)[0];
    run("_stepCfgCtx = { which: 'once', st: step }");
    sb.jobRenderStepCfgParams();
    function apply(input, attr, value) {
        input[attr] = value;
        input.listeners('change')[0].call(input);
    }
    const wave = () => sb.jobBuildChain(t, sb.boardLate, 'once', true)[0];
    apply(panel.children[0].children[0], 'checked', true);
    H.ok(!wave().dsl && wave().dslTemplate === 'timed_wave:下一波,{cps},{waveMs}', '普通点波改为定时后不再使用原来的单击指令');
    const warn = () => panel.children.some(c => c.textContent.includes('⚠'));
    apply(panel.children[1].children[1], 'value', '500');
    apply(panel.children[2].children[1], 'value', '900000');
    H.ok(warn() && wave().cps === 500 && wave().waveMs === 900000, '频率、时长超出运行范围时给出提示，不修改用户值');
    apply(panel.children[1].children[1], 'value', '100');
    H.ok(warn(), '只有时长超限也提示');
    apply(panel.children[2].children[1], 'value', '600000');
    H.ok(!warn(), '运行端允许的边界无需警告');
    apply(panel.children[0].children[0], 'checked', false);
    H.ok(wave().dsl === 'click:下一波' && !wave().dslTemplate, '改回普通点波后不再携带定时模板');
    sb.document.createElement('div').id = 'mpInserted';
    run("jobMoreAction = JOB_TIMED_WAVE_ACTION; jobMoreValues = { cps: 101 }; jobRefreshMoreInserted()");
    H.ok(reg.mpInserted.textContent.includes('⚠'), '更多动作插入界面也提示超限');
    run("jobMoreAction = { id: 'timed_wave', dslTemplate: 'click:下一波' }; jobRefreshMoreInserted()");
    H.ok(!reg.mpInserted.textContent.includes('⚠'), '其它模板不显示定时点波警告');

    console.log('7. 更多动作和自定义动作共用自由编排的执行板块选择');
    for (const id of ['mpBlock', 'cpBlock']) {
        sb.document.createElement('label').appendChild(sb.document.createElement('select')).id = id;
    }
    sb.document.createElement('div').id = 'morePicker';
    sb.jobSetBlockPlan(t, true, { version: 1, blocks: [{id:'once', actions:[]}, {id:'extra', finishing:true, actions:[]}] }, sb.boardLate);
    sb.jobOpenMorePicker('timed_wave');
    run('jobMoreValues.cps = 12');
    sb.jobConfirmMorePicker();
    sb.jobOpenCustomPicker();
    reg.cpBlock.value = 'block:extra';
    sb.jobConfirmCustomPicker();
    const blocks = sb.jobExportChains(t, sb.boardLate, true).chain_blocks.blocks;
    H.eq(blocks.map(b => b.actions.map(a => [a.action, a.cps ?? a.from])),
        [[['timed_wave', 12]], [['custom', 'A']]], '新动作及参数进入指定板块，旧来源不会自动加入');

    console.log('8. 手机直接选链、键盘完成与原地编辑');
    testTouchControls(sb, reg, run, host);
}

function testTouchControls(sb, reg, run, host) {
    const doc = sb.document;
    doc.body = doc.createElement('body');
    for (const id of ['cpInserted','gpInserted','genPicker','mpParams']) doc.createElement('div').id = id;
    doc.createElement('label').appendChild(doc.createElement('select')).id = 'gpBlock';
    doc.body.classList.add('m-app');
    reg.genPicker.dataset.ga = 'wave';
    sb.jobRenderCustomTarget();
    sb.jobRenderGenTarget();
    run("jobMoreAction = JOB_TIMED_WAVE_ACTION; jobMoreValues = { cps: 15, waveMs: 5000 }; jobRenderMoreTarget(); jobRenderMoreParams()");
    for (const prefix of ['cp','gp','mp']) {
        const select = reg[prefix + 'Block'];
        H.eq(select.children.map(o => o.value), ['block:once','block:extra','source'], prefix + ' 只列出当前关别的执行链和未编排');
        select.value = 'block:extra';
        select.onchange();
        H.eq(select.dataset.chainType, 'end', prefix + ' 选择收尾链后同步颜色');
        H.eq(select.value, 'block:extra', '选择任意自定义链后保留选择');
    }
    const duration = reg.mpParams.children[1].children[1];
    let inserted = 0;
    sb.jobConfirmMorePicker = () => { inserted++; };
    duration.blur = () => duration.dispatchEvent({ type: 'change', stopPropagation() {} });
    duration.value = '240000';
    duration.dispatchEvent({ type: 'keydown', key: 'Enter', stopPropagation() {}, preventDefault() {} });
    H.eq([duration.inputMode, run('jobMoreValues.waveMs'), inserted], ['numeric', 240000, 0],
        '安卓键盘完成时提交当前数值，不误插入动作');
    const area = doc.createElement('div');
    area.scrollTop = 0;
    area.getBoundingClientRect = () => ({ top: 60, bottom: 132 });
    doc.activeElement = duration;
    duration.matches = () => true;
    duration.closest = () => area;
    duration.getBoundingClientRect = () => ({ top: 207, bottom: 253 });
    sb.jobRevealActionInput();
    H.eq(area.scrollTop, 134, '键盘压缩高度后，焦点输入框回到可滚动区中央');
    duration.getBoundingClientRect = () => ({ top: 73, bottom: 119 });
    sb.jobRevealActionInput();
    H.eq(area.scrollTop, 134, '输入框可见时不抢滚动位置');
    let saved;
    sb.jobRenderCustomCfgInto(host, { act: 'swipe', from: 'B', to: 'C', ms: 0 }, patch => { saved = patch; });
    const fields = host.children[1].children;
    change(fields[0]._sel, 'A');
    H.eq([saved.from, saved.to, saved.ms], ['A', 'C', 0], '触屏编辑坐标保留原终点和 0 毫秒');
}

test().then(() => H.done('自定义动作')).catch(e => { console.error(e); process.exitCode = 1; });

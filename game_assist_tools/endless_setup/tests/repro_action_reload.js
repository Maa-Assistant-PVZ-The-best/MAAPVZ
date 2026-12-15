// node tests/repro_action_reload.js —— 刷新时先加载动作清单，再恢复和渲染本地三链。
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const { mkEl, ok, eq, done } = require('./harness');
const read = file => fs.readFileSync(path.join(__dirname, '..', 'static', file), 'utf8');
const saved = JSON.stringify({ tables: [{
    slotOrder: [{ key: 'ga:wave' }, { key: 'ga:speed', blockRef: 'speed-1', dsl: 'click:加速' }, { key: 'ga:wait', ms: 500 }],
    blockPlan: { version: 1, blocks: [{ id: 'once', actions: [{ ref: 'speed-1' }] }] }
}] });

async function reload(fail) {
    let release, calls = 0, writes = 0, retry, buttons = [];
    const cache = { maapvz_jobset_v1: saved };
    const delayed = new Promise(resolve => { release = resolve; });
    const s = {
        console, currentValues: {}, rows: 5, cols: 9, boardEarly: [], boardLate: [], plantRarityFilter: '',
        document: { getElementById: () => null, querySelector: () => mkEl('button'), createElement: mkEl,
            head: mkEl('head'), body: { replaceChildren(el) { retry = el; } } },
        localStorage: { getItem: key => cache[key], setItem: (key, value) => { writes++; cache[key] = value; } },
        clearTimeout, jobGetWorld: () => '', jobGetSubWorlds: () => [],
        async fetch(url) {
            if (url.endsWith('/generic.json')) {
                await delayed;
                if (fail) return { ok: false, status: 503 };
            } else if (fail && url.endsWith('/board.json')) {
                // 成功加载一个落子动作也不能掩盖通用清单失败。
                return { ok: true, json: async () => ({ actions: [{ id: 'test', name: '测试', armedNo: 99, dslType: 'tap' }] }) };
            }
            return { ok: true, json: async () => JSON.parse(read(url.slice('/static/'.length))) };
        }
    };
    s.window = s;
    vm.createContext(s);
    for (const file of ['14-onload.js', '15-board-actions.js', '20-jobset-core.js', '21-jobset-levels.js',
        '22-jobset-chain.js', '23-jobset-end.js', '24-jobset-fields.js', '27f-jobset-export.js',
        '28-jobset-io.js', '29-jobset-init.js', '31-jobset-adv.js', '52-jobset-actions.js', '53-jobset-blocks.js']) {
        vm.runInContext(read('js/' + file), s, { filename: file });
    }
    for (const fn of ['enableTooltips', 'observeNewElements', 'renderSlotRemarks', 'initBoards', 'initTabs',
        'buildOptionUI', 'getRootOptionNames', 'renderQuickSwitches', 'renderRightPanelSwitches', 'updateRightPanelSwitches',
        'initLateFeedIntervals', 'updateLateFeedIntervalsVisibility', 'initEarlyFeedIntervals', 'updateEarlyFeedIntervalsVisibility',
        'updatePreview', 'loadDefaults', 'setStatus', 'jobSetWorldUI', 'jobFillForm', 'jobRenderTabs', 'jobRenderSlots',
        'jobSyncForm', 'jobLoadWorlds']) s[fn] = () => {};
    // 只保留 jobInit 中的恢复与首屏渲染。棋盘角标会规范化当前链并写回原表。
    const table = () => vm.runInContext('jobTables[0]', s);
    s.renderAllBoards = () => s.jobBuildGlobalSeq(s.boardEarly, table(), 'once');
    s.jobInit = () => {
        calls++;
        if (s.jobLoadLocal()) s.jobLoadTable(0, true);
    };
    s.jobRenderGenActions = () => { buttons = s.jobInsertableActions().map(a => a.id); };
    const loading = s.onload();
    await new Promise(resolve => setImmediate(resolve));
    eq(calls, 0, '通用动作仍在加载时不会恢复并重写动作链');
    release();
    await loading;
    if (fail) {
        ok(!calls && !writes, '通用动作加载失败时不初始化作业集、不覆盖原缓存');
        ok(!s.document.body.inert && retry?.listeners('click').length, '加载失败时可以点击重试');
        return;
    }
    ok(calls === 1 && table(), '清单就绪后恢复一次本地作业集');
    ok(!s.document.body.inert && buttons.includes('speed'), '动作就绪后立即显示加速按钮并允许操作');
    s.jobFlushLocal();
    ok(writes > 0, '首屏渲染后的草稿能重新写入缓存');
    const order = JSON.parse(cache.maapvz_jobset_v1).tables[0].slotOrder;
    eq(order.map(a => a.key), ['ga:wave', 'ga:speed', 'ga:wait'], '刷新后再次缓存保留加速及其顺序');
    const actions = s.jobExportChains(table(), s.boardEarly, false).chain_blocks.blocks[0].actions;
    eq(actions.map(a => [a.action, a.dsl]), [['speed', 'click:加速']], '自由编排仍能通过原引用导出加速');
}

reload(false).then(() => reload(true)).then(() => done('刷新恢复通用动作'))
    .catch(e => { console.error(e); process.exitCode = 1; });

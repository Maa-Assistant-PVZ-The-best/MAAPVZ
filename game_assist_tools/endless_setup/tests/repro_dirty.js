// 回归测试：作业集切换、保存、删除和缓存恢复中的未保存改动防护。
// 运行 node tests/repro_dirty.js。加载真实入口，只模拟网络、存储、绘制及空动作链。
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const { mkEl, ok, eq, done } = require('./harness');

function job(code) {
    return { code, name: '作业' + code, everyN: 23, tables: [{ label: code }], outer_pick: { mode: 'confirm' } };
}
function response(data) { return { json: async () => data }; }

async function mkSandbox(cache = {}) {
    const els = {}, handlers = {};
    for (const id of ['jobSelect', 'jobPickLabel', 'jobStatus', 'jobSaveBtn', 'jobDeleteBtn', 'tfLineupMode',
        'tfBossLineupMode', 'plantPickerClose', 'plantSearch', 'plantPicker']) mkEl('div', els).id = id;
    const sel = els.jobSelect;
    Object.defineProperties(sel, {
        options: { get: () => sel.children },
        value: {
            get: () => sel.children[sel.selectedIndex]?.value || '',
            set: v => { sel.selectedIndex = sel.children.findIndex(o => o.value === v); }
        }
    });
    const s = {
        console, els, sel, requests: [], questions: [], answer: true, rows: 5, cols: 9,
        boardEarly: [], boardLate: [], plantRarityFilter: '',
        document: {
            body: mkEl('body', els), head: mkEl('head', els),
            getElementById: id => els[id] || null, createElement: t => mkEl(t, els), addEventListener() {}
        },
        localStorage: {
            getItem: key => cache[key], setItem: (key, v) => { cache[key] = v; },
            removeItem: key => { delete cache[key]; }
        },
        addEventListener(t, fn) { (handlers[t] ||= []).push(fn); },
        beforeUnload() {
            const ev = { preventDefault() { this.prevented = true; } };
            handlers.beforeunload.forEach(fn => fn(ev));
            return ev;
        },
        setTimeout(fn) { fn(); return 1; }, clearTimeout() {},
        confirm(q) { s.questions.push(q); return s.answer; },
        prompt: (q, name) => name, alert() {},
        FileReader: class { readAsText(file) { this.result = JSON.stringify(file); this.onload(); } },
        async fetch(url, opts) {
            const body = opts && JSON.parse(opts.body);
            s.requests.push([url, body]);
            if (s.intercept) {
                const result = s.intercept(url, body, opts && opts.headers);
                if (result) return result;
            }
            if (url === '/list_jobs') return response({ jobs: ['A', 'B', 'C'].map(job), current: 'B' });
            if (url.startsWith('/load_job?code=')) return response({ status: 'success', job: job(url.split('=')[1]) });
            return response({ status: 'success' });
        },
        jobAllSlotKeys: () => [], jobGetWorld: () => '', jobGetSubWorlds: () => [], jobLoadPlants: async () => {}
    };
    s.window = s;
    for (const fn of ['jobFillForm', 'jobSyncForm', 'jobHideCellDetail', 'jobRenderTabs', 'jobRenderSlots',
        'jobRenderSeqChains', 'renderAllBoards', 'jobOuterRefreshBadge', 'jobSetWorldUI', 'jobLoadFavs', 'setStatus',
        'jobBindEndParams', 'jobRenderEndParams', 'jobBindBoardMore', 'jobInstallSlotHotkeys', 'jobSyncSupplyVisibility',
        'jobInitSeqDrawer', 'jobRenderPlantGrid', 'jobClosePicker', 'jobConfirmPick']) s[fn] = () => {};
    vm.createContext(s);
    // 模型：gpt-6.3-astra，思考强度：ultra
    // 在 jobInit 之前载入真实局外选卡状态，缓存、读取与导出使用同一份列表。
    for (const file of ['16-jobset-reserved.js', '20-jobset-core.js', '24-jobset-fields.js', '27f-jobset-export.js', '28-jobset-io.js',
        '29-jobset-init.js', '31-jobset-adv.js', '32-jobset-outer.js', '38-jobset-notes.js', '45-jobset-dirty.js']) {
        vm.runInContext(fs.readFileSync(path.join(__dirname, '..', 'static', 'js', file), 'utf8'), s, { filename: file });
    }
    // 空棋盘不含落点，保留实际导出和兼容视图的组装过程。
    s.jobEnsureSeq = () => {};
    s.jobGetChainOrder = () => [];
    s.hide = () => (handlers.pagehide || []).forEach(fn => fn({}));
    s.edit = label => { vm.runInContext('jobTables[0]', s).label = label; s.jobSaveLocal(); };
    s.label = () => s.jobBuild().tables[0].label;
    s.jobInit();
    await new Promise(resolve => setImmediate(resolve));
    return s;
}

async function testLegacyTables() {
    const s = await mkSandbox();
    const load = tables => {
        s.jobApplyLoaded({ tables }, 'legacy');
        return s.jobBuild().tables;
    };
    const migrated = load([
        { from_level: 50, on_restart: { count: 1, to: 2 } },
        { from_level: 70, levels: [70] },
        { from_level: 1 },
        { from_level: 100 }
    ]);
    eq(migrated.map(t => [t.levels[0], t.levels.at(-1), t.levels.length]),
        [[50, 99, 50], [70, 70, 1], [1, 49, 49], [100, 149, 50]],
        '旧表按起始关排序切片，不改变表序，也不把重开用表当作分界');
    eq(migrated[0].on_restart.to, 2, '旧表迁移不改变重开目标');
    eq(load([{ from_level: 1 }, { from_level: 50 }]).map(t => t.levels.length),
        [49, 100], '缺少 to_level 时第一张表不会遮住后续表');
    eq(load([{ from_level: 3, to_level: 10 }, { from_level: 50 }, { from_level: 50 }]).map(t => t.levels.length),
        [49, 0, 100], '旧选表逻辑首表兜底，相同起始关以最后一张为准');
    eq(load([{ levels: [1, 4] }, { from_level: 2, to_level: 4 }]).map(t => t.levels),
        [[1, 4], [2, 3]], '混合图层遵从 levels 与左闭右开的显式区间');
    const cache = await mkSandbox({ maapvz_jobset_v1: JSON.stringify({
        tables: [{ levels: null, cover: { picks: [3, 17] }, artifactBody: 'small', artifact_body: 'mid',
            lineupMode: 'plants', squad: 3, battleWaitMs: 0, battle_wait_ms: 20, autoWave: false, non_boss: { auto_wave: true },
            bossArtifactBody: null, boss_artifact_body: 'big' }]
    }) });
    const cached = cache.jobBuild().tables[0];
    eq([cached.levels, cached.artifact_body, cached.boss_artifact_body],
        [[3, 17], 'small', null], '缓存里未物化的点选关卡和最新编辑的神器体型优先');
    eq([cached.squad, cached.battle_wait_ms, cached.non_boss.auto_wave],
        [null, 0, false], '旧缓存不能用上次导出的字段覆盖用户刚切换的阵容和开关');

    const legacy = load([{ lineup: { plants: ['坚果', '火炬'], artifact: '葫芦' },
        battle_wait_ms: 125, non_boss: { auto_wave: false, zombie_speed: true },
        boss_lineup: { plants: ['南瓜'], artifact: '魔豆' } }])[0];
    eq([legacy.lineup.plants, legacy.lineup.artifact, legacy.boss_lineup.plants, legacy.boss_lineup.artifact],
        [['坚果', '火炬'], '葫芦', ['南瓜'], '魔豆'], '只有运行端阵容时恢复普通关和 Boss 的选卡、神器及较短的 Boss 阵容');
    eq([legacy.battle_wait_ms, legacy.non_boss.auto_wave, legacy.non_boss.zombie_speed],
        [125, false, true], '旧作业仅有运行端字段时保留战前等待和两个开关');
    const off = load([{ squad: 3, squadEnabled: false, battle_wait_ms: 0, battleWaitMs: 250 }])[0];
    eq([off.squad, off.battle_wait_ms], [null, 0], '按运行端读取显式禁用的编队与零等待');
    eq(load([{ slots: { 1: '坚果' }, bossLineupMode: 'plants', boss_lineup: { plants: [] } }])[0].boss_lineup.plants,
        [], '明确的 Boss 空阵容不应复活沿用的植物');
    eq(load([{ slots: { 1: '坚果' }, bossLineupMode: 'plants', bossSlots: {}, boss_lineup: { plants: ['南瓜'] } }])[0].boss_lineup.plants,
        ['南瓜'], '旧文件的覆盖层只有空对象时仍可恢复独立的 Boss 选卡');
    eq(load([{ slots: { 3: '坚果' }, bossLineupMode: 'plants', bossSlots: {}, boss_lineup: { plants: ['坚果'] } }])[0].bossSlots,
        {}, '已有的 Boss 沿用状态不被导出的紧凑列表覆盖');
}

// 模型：gpt-6.3-astra，思考强度：ultra
async function testOuterPickCapacity() {
    const cache = {};
    const s = await mkSandbox(cache);
    const manual = Array.from({ length: 80 }, (_, i) => '手选' + i);
    const raw = job('A');
    raw.tables[0].slots = { 1: '普通', 2: '沿用' };
    raw.tables[0].bossSlots = { 1: '首领专用' };
    raw.outer_pick = { mode: 'auto', plants: [...manual, '普通', '沿用'], order: ['过期', '首领专用', '首领专用', ...manual] };
    s.jobApplyLoaded(raw, 'A');
    const table = vm.runInContext('jobTables[0]', s);
    eq(s.jobOuterEffective(), ['首领专用', '普通', '沿用'], '旧名单只保留黄框，首领专用植物不被 80 株旧手选截断');
    table.slots[3] = '新增';
    const expected = ['首领专用', '普通', '沿用', '新增'];
    eq(s.jobOuterEffective(), expected, '新增的黄框排在原优先顺序后面');
    eq(s.jobCollectUsed().plants, ['普通', '首领专用', '沿用', '新增'], '备注只统计普通关和首领关使用的植物');
    s.jobFindPlant = name => ({ name, has_img: true, has_img_endless: true });
    s.questions.length = 0;
    await s.jobSave();
    const saved = s.requests.find(([url]) => url === '/save_job')?.[1];
    eq(saved.outer_pick.plants, expected, '实际保存只包含有序黄框');
    eq(saved.outer_pick.order, expected, '导出的顺序与黄框名单完全相同');
    ok(saved.outer_pick.fill_remaining && !s.questions.length, '不足 80 株时启用游戏内补齐，无需确认');
    s.jobApplyLoaded(saved, 'A');
    eq(s.jobOuterEffective(), expected, '重新加载保留已保存顺序');
    // 模型：gpt-6.3-astra，思考强度：ultra
    // 按真实面板的卡片点击排序，检查旧手选不出现在界面里。
    for (const id of ['outerPicker', 'outerGrid', 'outerPickCountText', 'outerReorderBtn', 'outerModeBtn']) {
        mkEl('div', s.els).id = id;
    }
    const grid = s.els.outerGrid;
    grid.contains = () => false;
    grid.replaceChildren = () => { grid.innerHTML = ''; };
    s.document.createElement = tag => {
        const el = mkEl(tag, s.els);
        el.append = (...children) => children.forEach(child => el.appendChild(child));
        return el;
    };
    s.jobFavKey = p => p.name;
    await s.jobOpenOuterPicker();
    eq(grid.children.map(cell => cell.dataset.name), expected, '排序面板只显示实际黄框植物');
    s.jobOuterToggleReorder();
    s.jobOuterToggle({ name: manual[0] });
    const click = name => grid.children.find(cell => cell.dataset.name === name).dispatchEvent({ type: 'click' });
    click('沿用');
    click('普通');
    click('普通');
    // 模型：GPT-6，思考强度：未知。排序中途切换只读图集，核对筛选、预览和写回隔离。
    for (const id of ['outerAtlasTools', 'outerAtlasBtn', 'outerAtlasCollected', 'outerAtlasMissing',
        'outerAtlasSearch', 'outerAtlasRarity', 'outerAtlasStatus', 'outerTitle']) mkEl('div', s.els).id = id;
    s.els.outerPicker.toggleAttribute = (key, on) => on
        ? s.els.outerPicker.setAttribute(key, '') : s.els.outerPicker.removeAttribute(key);
    s.Option = class { constructor(text, value) { this.text = text; this.value = value; } };
    const rarity = s.els.outerAtlasRarity;
    rarity.replaceChildren = first => { rarity.children = [first]; rarity.value = first.value; };
    rarity.add = item => rarity.appendChild(item);
    s.testAtlas = [
        { name: '普通', en: 'sample', rarity: '蓝', has_img: false, has_img_endless: true, img_endless: '/plants/endless/sample.png' },
        { name: '非黄框', en: 'other', rarity: '绿', has_img_endless: true },
        { name: '缺局外图', rarity: '蓝', has_img: true, has_img_endless: false },
        { name: '无状态', rarity: '紫' }
    ];
    vm.runInContext('plantCache = testAtlas', s);
    const beforeAtlas = JSON.stringify(cache);
    const atlasNames = () => grid.children.map(cell => cell.dataset.name);
    s.jobOuterSetAtlas('collected');
    eq(atlasNames(), ['普通', '非黄框'], '图集列出所有已收集局外图，忽略局内状态和黄框限制');
    eq(grid.children[0].children[0].children[0].src, s.testAtlas[0].img_endless, '已收集图集展示实际局外识别图');
    ok(s.els.outerAtlasStatus.textContent.includes('状态未知'), '未知状态不混入已收集或缺图');
    click('普通');
    rarity.value = '蓝';
    s.jobOuterRenderGrid();
    eq(atlasNames(), ['普通'], '按品质筛选已收集图集');
    s.jobOuterSetAtlas('missing');
    eq(atlasNames(), ['缺局外图'], '缺图依据局外识别模板，切换时保留品质筛选');
    s.els.outerAtlasSearch.value = 'SAMPLE';
    s.jobOuterSetAtlas('collected');
    eq(atlasNames(), ['普通'], '英文搜索忽略大小写');
    s.els.outerAtlasSearch.value = '别的植物';
    s.jobOuterRenderGrid();
    ok(grid.children[0].textContent.includes('没有符合条件'), '图集筛选无匹配时显示空状态');
    s.jobOuterSetAtlas('');
    eq(atlasNames(), expected, '返回选卡恢复排序池');
    eq(vm.runInContext('outerReorder.seq', s), ['沿用'], '点图不改变进行中的排序');
    ok(beforeAtlas === JSON.stringify(cache), '图集浏览不写作业或收藏');
    s.jobCloseOuterPicker();
    const reordered = ['沿用', '首领专用', '普通', '新增'];
    eq(s.jobOuterEffective(), reordered, '关闭时保留点选顺序，其余黄框按原顺序排在末尾');
    s.jobOuterSetMode('oneclick');
    ok(s.els.outerReorderBtn.hidden && !grid.children.some(cell => cell.dataset.name), '一键选取模式隐藏排序和黄框列表');
    s.jobOuterSetAtlas('missing');
    eq(atlasNames(), ['缺局外图'], '一键选取仍可独立查缺图，重新打开清空筛选');
    s.jobOuterSetAtlas('');
    eq(s.jobBuild().outer_pick.mode, 'oneclick', '浏览不改变局外执行方式');
    const restored = await mkSandbox(cache);
    restored.jobOuterSetMode('auto');
    eq(restored.jobOuterEffective(), reordered, '本地草稿刷新后切回黄框优先，保留已排顺序');
    s.jobRestoreOuterPick({ mode: 'auto', plants: ['沿用', manual[0], '首领专用'] }, false);
    eq(s.jobOuterEffective(), ['沿用', '首领专用', '普通', '新增'], '旧文件缺少 order 时沿用 plants 顺序，遗漏植物按表追加');
    // 模型：gpt-6.3-astra，思考强度：ultra
    s.jobRestoreOuterPick({ mode: 'auto' }, false);
    eq(s.jobOuterEffective(), ['普通', '首领专用', '沿用', '新增'], '默认按表逐槽交错普通关和首领关');

    const blank = await mkSandbox();
    // 模型：gpt-6.3-astra，思考强度：ultra
    eq(blank.jobBuild().outer_pick.mode, 'auto', '新建作业仍默认黄框优先');
    const legacy = await mkSandbox();
    const oldJob = job('A');
    delete oldJob.outer_pick;
    oldJob.tables[0].slots = { 1: '普通', 2: '沿用' };
    for (const [code, mode] of [['A', 'confirm'], ['', 'auto']]) {
        const cached = await mkSandbox({ maapvz_jobset_v1: JSON.stringify({
            meta: { code }, tables: oldJob.tables
        }) });
        eq(cached.jobBuild().outer_pick.mode, mode, '旧缓存区分已有作业和新建草稿');
    }
    legacy.jobFindPlant = s.jobFindPlant;
    legacy.jobApplyLoaded(oldJob, 'A');
    await legacy.jobSave();
    const resaved = legacy.requests.find(([url]) => url === '/save_job')[1];
    eq(resaved.outer_pick, { mode: 'confirm', plants: [], order: [] }, '旧文件无局外配置，原样保存仍复用游戏内配置');
    legacy.jobApplyLoaded(resaved, 'A');
    eq(legacy.jobBuild().outer_pick.mode, 'confirm', '重载后不切换为清空补选');
    legacy.jobImportJobset({ ...oldJob, outer_pick: {} });
    eq(legacy.jobBuild().outer_pick.mode, 'confirm', '导入空局外配置也复用当前配置');
    for (const [rawPick, expectedMode] of [
        [{ plants: [null, 1, '  '], order: [] }, 'confirm'],
        [{ mode: ' confirm ', fill_remaining: true }, 'confirm'],
        [{ mode: 'oneclick', plants: ['普通'] }, 'oneclick'],
        [{ mode: 'auto' }, 'auto'], [{ fill_remaining: true }, 'auto'],
        [{ plants: ['旧手选'] }, 'auto'], [{ order: [' 沿用 '] }, 'auto']
    ]) {
        legacy.jobRestoreOuterPick(rawPick, false);
        eq(legacy.jobBuild().outer_pick.mode, expectedMode, '旧配置匹配运行时模式 ' + JSON.stringify(rawPick));
    }
    eq(legacy.jobBuild().outer_pick.order, ['沿用', '普通'], '旧名单去除首尾空白后恢复黄框顺序');
    blank.jobApplyLoaded({ ...job('A'), outer_pick: { mode: 'auto', plants: manual } }, 'A');
    await blank.jobSave();
    const empty = blank.requests.find(([url]) => url === '/save_job')?.[1]?.outer_pick;
    ok(empty && empty.fill_remaining && !empty.plants.length && !empty.order.length && !blank.questions.length,
        '没有黄框也可直接保存，由游戏内补齐全部植物');

    const active = vm.runInContext('jobTables', s);
    active.length = 0;
    for (let i = 0; i < 11; i++) {
        const slots = {};
        for (let j = 1; j <= 8 && i * 8 + j <= 80; j++) slots[j] = '锁定' + (i * 8 + j);
        active.push({ ...table, slots, bossSlots: {}, levels: [i + 1] });
    }
    active[10].slots[1] = '锁定1';
    eq(s.jobBuild({ forWrite: true }).outer_pick.plants.length, 80, '跨表重复只占一个名额，恰好 80 种时允许导出');
    active[10].bossSlots[1] = '首领专用';
    s.jobUncoveredLevels = () => [];
    s.requests.length = 0;
    await s.jobSave();
    ok(!s.requests.some(([url]) => url === '/save_job') && s.els.jobStatus.textContent.includes('81'),
        '必需植物超限时阻止保存并说明实际数量');
    s.els.jobStatus.textContent = '';
    s.jobExportJobset();
    ok(s.els.jobStatus.textContent.includes('81') && s.jobIsDirty(), '直接下载也拦截超限，仍可继续编辑草稿');
    for (const mode of ['oneclick', 'confirm']) {
        s.jobRestoreOuterPick({ mode }, false);
        const outer = s.jobBuild({ forWrite: true }).outer_pick;
        eq([outer.plants, outer.order, 'fill_remaining' in outer], [[], [], false],
            mode + ' 不读取列表，不受自动选卡上限校验影响');
    }
}

async function run() {
    console.log('1. 初始化、渲染、脏标记和关页保护');
    const cache = {};
    const s = await mkSandbox(cache);
    const badge = () => s.els.jobDirtyBadge.classList.contains('on');
    eq(s.sel.value, '', '空白模板不自动选中服务器 current');
    eq(s.requests.length, 1, '初始化只拉取一次列表');
    s.jobSaveLocal(); s.jobSaveLocal();
    ok(!s.jobIsDirty() && !badge() && !s.beforeUnload().prevented, '初始渲染和重复缓存不误报');
    await s.jobOnSelect('A');
    eq([s.label(), s.sel.value, s.jobIsDirty()], ['A', 'A', false], '载入磁盘文件后建立干净基线');
    s.edit('在编辑');
    const ev = s.beforeUnload();
    ok(badge() && s.jobIsDirty() && ev.prevented && ev.returnValue === '', '改动后显示胶囊并拦截关页');
    const indicator = s.els.jobDirtyBadge;
    eq([indicator.tagName, indicator.getAttribute('role'), indicator.listeners('click').length],
        ['span', 'status', 0], '未保存提示只读，不提供额外保存入口');
    indicator.dispatchEvent({ type: 'click' });
    ok(s.jobIsDirty() && !s.requests.some(([url]) => url === '/save_job'), '点击提示不会写文件或清除草稿标记');
    const jsDir = path.join(__dirname, '..', 'static', 'js');
    const writers = fs.readdirSync(jsDir).filter(file => file.endsWith('.js') &&
        /fetch\(\s*['"]\/save_job['"]/.test(fs.readFileSync(path.join(jsDir, file), 'utf8')));
    eq(writers, ['27f-jobset-export.js'], '只有主保存流程向 /save_job 写文件');
    s.edit('A');
    ok(!badge() && !s.jobIsDirty(), '撤回到原内容，自动恢复干净');
    s.edit('草稿');

    console.log('2. 切换、新建、导入和删除取消时保留同一份草稿');
    s.requests.length = 0;
    s.answer = false;
    s.sel.value = 'B';
    await s.jobOnSelect({ type: 'change' });
    eq(s.questions.length, 1, '一次切换只确认一次');
    await s.jobOnSelect('');
    s.jobImportJobset(job('B'));
    await s.jobDelete();
    eq(s.requests.map(r => r[0]), ['/load_job?code=B'], '取消后不写 current、不删除文件');
    eq([s.sel.value, s.els.jobPickLabel.textContent, s.label(), s.jobIsDirty()],
        ['A', '作业A', '草稿', true], '选择器、标题、内容和脏标记保持一致');
    ok(s.questions.at(-1).includes('作业A') && s.questions.at(-1).includes('未保存'), '删除确认说明实际文件及未保存改动');
    s.answer = true;
    s.sel.value = 'B';
    await s.jobDelete();
    eq([s.sel.value, s.requests.length], ['A', 1], '即使选择器意外错位也不发送删除请求');
    s.intercept = () => response({ status: 'error' });
    await s.jobOnSelect('B');
    await s.jobDelete();
    s.prompt = () => 'changed';
    await s.jobSave();
    eq([s.jobCurrentName(), s.jobCurrentCode(), s.sel.value, s.label(), s.jobIsDirty()],
        ['作业A', 'A', 'A', '草稿', true], '载入、删除、改名保存失败均保留原文件与草稿');
    s.intercept = null;
    await s.jobSetCurrent('A');
    ok(s.jobIsDirty(), '设为当前不等于写盘');
    const restored = await mkSandbox(cache);
    eq([restored.sel.value, restored.label(), restored.jobIsDirty()], ['A', '草稿', true], '刷新恢复未保存草稿');

    console.log('3. 导入校验及本地文件关联');
    s.jobImportJobset({ tables: [null] });
    eq([s.label(), s.sel.value, s.jobIsDirty()], ['草稿', 'A', true], '畸形文件不会清空原棋盘');
    s.jobImportJobset({ tables: [{ boardEarly: [[[null]]] }] });
    eq([s.label(), s.sel.value, s.jobIsDirty()], ['草稿', 'A', true], '无效落子不会覆盖原棋盘');
    s.jobImportJobset({ tables: [{}, {}] });
    eq(vm.runInContext('jobTables.map(t => t.colorIdx)', s), [0, 1], '旧文件缺少色块时在新表中分配');
    s.jobImportJobset(job('B'));
    await s.jobLoadList();
    eq([s.label(), s.sel.value, s.jobIsDirty()], ['B', '', true], '导入文件仍未保存，即便代码同名也不关联本地文件');
    const imported = await mkSandbox(cache);
    eq([imported.sel.value, imported.label(), imported.jobIsDirty()], ['', 'B', true], '刷新后导入稿仍受保护');
    s.prompt = (q, name) => name;
    const saveClicks = s.els.jobSaveBtn.listeners('click');
    eq(saveClicks.length, 1, '主界面的「保存此作业集」只绑定一次');
    await saveClicks[0]();
    eq([s.sel.value, s.jobIsDirty(), badge()], ['B', false, false], '导入后保存，关联文件并清除脏标记');
    const saved = await mkSandbox(cache);
    eq([saved.sel.value, saved.label(), saved.jobIsDirty()], ['B', 'B', false], '刷新已保存内容不会误报');
    s.intercept = url => url === '/set_current_job' && response({ status: 'error' });
    await s.jobSave();
    ok(!s.jobIsDirty() && s.els.jobStatus.textContent.includes('未能设为当前'), '写盘成功但设为当前失败时，明确区分两种结果');

    console.log('4. 延迟响应不能清除后续修改或替换新棋盘');
    s.edit('发送时');
    s.intercept = url => { if (url === '/save_job') s.edit('等待时'); };
    await s.jobSave();
    ok(s.jobIsDirty() && badge(), '请求期间的新增改动仍未写盘');
    s.edit('发送时');
    ok(!s.jobIsDirty(), '恢复到请求中实际发送的版本才变干净');
    let reply;
    s.intercept = url => url === '/load_job?code=A' && new Promise(resolve => { reply = resolve; });
    const first = s.jobOnSelect('A');
    await s.jobOnSelect('C');
    reply(response({ status: 'success', job: job('A') }));
    await first;
    eq([s.sel.value, s.label()], ['C', 'C'], '连续点选时忽略旧载入结果');
    s.intercept = url => url === '/save_job' && new Promise(resolve => { reply = resolve; });
    const saving = s.jobSave();
    await new Promise(resolve => setImmediate(resolve));
    await s.jobOnSelect('A');
    s.edit('新棋盘');
    reply(response({ status: 'success' }));
    await saving;
    eq([s.sel.value, s.label(), s.jobIsDirty()], ['A', '新棋盘', true], '旧保存响应不切回原文件、不清除新棋盘脏标记');
    s.intercept = url => url === '/delete_job' && new Promise(resolve => { reply = resolve; });
    const deleting = s.jobDelete();
    await s.jobOnSelect('C');
    reply(response({ status: 'success' }));
    await deleting;
    eq([s.sel.value, s.label()], ['C', 'C'], '旧删除响应不清空新棋盘');
    s.intercept = url => { if (url === '/delete_job') s.edit('删除后继续编辑'); };
    await s.jobDelete();
    eq([s.sel.value, s.label(), s.jobIsDirty()], ['', '删除后继续编辑', true], '等待删除期间的修改保留为草稿');
    s.intercept = null;
    await s.jobOnSelect('A');
    await s.jobDelete();
    eq([s.sel.value, s.label(), s.jobGetEveryN(), s.jobIsDirty()], ['', '', 10, false], '删除成功后完整恢复默认值');
    await s.jobOnSelect('B');
    await s.jobOnSelect('');
    eq([s.sel.value, s.label(), s.jobGetEveryN(), s.jobIsDirty()], ['', '', 10, false], '确认新建时清空选择和高级选项');
    console.log('5. 磁盘、缓存两条读回路径和旧格式迁移');
    const raw = job('A');
    raw.tables[0].squad = 3;
    raw.tables[0].bossLineupMode = '';
    raw.tables[0].boss_squad = 3;
    raw.tables[0].compiled = { normal: { data: '预编译副本' } };
    raw.tables[0].non_boss = { once_chain: [] };
    raw.tables[0].boss = { loop_chain: [] };
    raw.mode_check = { enable: true, expect: 'training', on_missing: 'abort' };
    s.jobApplyLoaded(raw, 'A');
    const table = vm.runInContext('jobTables[0]', s);
    ok(!('compiled' in table) && !('non_boss' in table) && !('boss' in table), '编辑器和撤销栈不保留可重新生成的编译结果或链副本');
    Object.assign(table, { colorIdx: 4, color: '#1a2b3c', iconMode: 'plant', iconPlant: '坚果' });
    s.jobSaveLocal();
    ok(s.jobIsDirty(), '只改表的颜色和头像也提示未保存');
    table.artifactBody = 'small';
    table.bossArtifactBody = 'big';
    const disk = JSON.parse(JSON.stringify(s.jobBuild()));
    s.jobApplyLoaded(disk, 'A');
    const sizeBack = s.jobBuild().tables[0];
    eq([sizeBack.artifact_body, sizeBack.boss_artifact_body], ['small', 'big'], '保存重开后保留两侧的葫芦体型');
    const back = vm.runInContext('jobTables[0]', s);
    eq([back.colorIdx, back.color, back.iconMode, back.iconPlant], [4, '#1a2b3c', 'plant', '坚果'], '表的颜色和头像随文件读回');
    back.deckNo = 5;
    eq([back.bossLineupMode, s.jobBuild().tables[0].boss_squad], ['', 5], 'Boss 沿用普通编队时，重载后继续跟随普通关');
    s.jobSaveLocal();
    const reloaded = await mkSandbox(cache);
    eq(reloaded.jobBuild().mode_check, raw.mode_check, '刷新保留作业集级的模式设置');
    eq([reloaded.jobBuild().tables[0].squad, reloaded.jobBuild().tables[0].boss_squad], [5, 5], '缓存恢复编队与沿用关系');
    s.jobApplyLoaded({ tables: [{ boss_squad: 4 }] }, 'B');
    eq(s.jobBuild().tables[0].bossLineupMode, 'deck', '旧格式只给 boss_squad 时仍能识别独立编队');
    await testLegacyTables();
    const old = { tables: [{ lineupMode: 'deck', deckNo: 2, on_restart: { count: 1, to: 2 },
        onRestart: { count: 0, to: 0 }, bossEndSettleMs: 0, bossEndOrder: [], bossEndAfterRestarts: 10 }] };
    const migrated = await mkSandbox({ maapvz_jobset_v1: JSON.stringify(old) });
    const mt = vm.runInContext('jobTables[0]', migrated);
    eq([mt.lineupMode, mt.deckNo, mt.onRestart.count, mt.bossEndSettleMs, 'bossEndAfterRestarts' in mt],
        ['deck', 2, 0, 0, false], '旧缓存优先保留编辑器数据和 0 毫秒，丢弃已废弃字段');
    const broken = await mkSandbox({ maapvz_jobset_v1: JSON.stringify({ tables: [{ label: '不完整' }, null] }) });
    eq(vm.runInContext('jobTables.map(t => t && t.label)', broken), [''], '损坏的缓存不会把半份配置留在编辑器');

    console.log('6. 页面离开时补写最后一次防抖缓存');
    let pending;
    const quick = await mkSandbox(cache);
    quick.setTimeout = fn => { pending = fn; return 12; };
    quick.clearTimeout = () => { pending = null; };
    quick.edit('刚落子就刷新');
    quick.hide();
    const latest = await mkSandbox(cache);
    eq([latest.label(), latest.jobIsDirty(), !!pending], ['刚落子就刷新', true, false], '300ms 内离开仍恢复最后的改动');
    console.log('7. 新建 / 导入 / 改名不能静默覆盖已有文件');
    const target = await mkSandbox();
    const headers = [];
    target.intercept = (url, body, header) => {
        if (url !== '/save_job') return;
        headers.push(header['If-None-Match'] || '');
        if (header['If-None-Match'] === '*') return response({ status: 'exists' });
    };
    target.jobImportJobset(job('B'));
    target.answer = false;
    await target.jobSave();
    eq([headers, target.sel.value, target.jobIsDirty()], [['*'], '', true], '拒绝覆盖同码文件，保留导入草稿');
    ok(target.questions.at(-1)?.includes('B.json'), '覆盖确认标明实际文件名');
    target.answer = true;
    headers.length = 0;
    await target.jobSave();
    eq([headers, target.sel.value, target.jobIsDirty()], [['*', ''], 'B', false], '明确同意后才覆盖');
    headers.length = 0;
    await target.jobSave();
    eq(headers, [''], '直接保存当前本地文件不再弹额外确认');
    headers.length = 0;
    target.prompt = () => 'another';
    target.answer = false;
    await target.jobSave();
    eq([headers, target.jobCurrentCode()], [['*'], 'B'], '改名冲突时能保留原文件关联');
    const fresh = await mkSandbox();
    fresh.prompt = () => 'CuRrEnT';
    let created;
    fresh.intercept = (url, body, h) => { if (url === '/save_job') created = [body.code, h['If-None-Match']]; };
    await fresh.jobSave();
    ok(created && created[1] === '*' && /^pvz_/.test(created[0]), '新建时自动避开 current.json，保留用户填写的显示名');
    eq(fresh.jobCurrentName(), 'CuRrEnT', '保留原始大小写');
    console.log('8. 网页命名框与取消保存');
    const embedded = await mkSandbox();
    await embedded.jobOnSelect('A');
    embedded.edit('未完成');
    embedded.prompt = () => { throw new Error('该浏览器不支持 prompt'); };
    const modal = embedded.els.jobSaveModal = mkEl('dialog');
    const field = embedded.els.jobSaveName = mkEl('input');
    field.select = () => {};
    modal.showModal = () => {};
    const cancel = embedded.jobSave();
    await new Promise(resolve => setImmediate(resolve));
    eq(field.value, '作业A', '默认选中已有名称');
    field.value = '不采用';
    modal.onclose();
    await cancel;
    ok(embedded.jobIsDirty() && !embedded.requests.some(r => r[0] === '/save_job'), '取消命名不写文件，草稿还在');
    const confirm = embedded.jobSave();
    await new Promise(resolve => setImmediate(resolve));
    modal.returnValue = 'save';
    modal.onclose();
    await confirm;
    ok(!embedded.jobIsDirty() && embedded.jobCurrentCode() === 'A', '不支持 prompt 也能保存');
    const blocks = await mkSandbox();
    await blocks.jobOnSelect('A');
    const build = blocks.jobBuild;
    blocks.jobBuild = () => {
        const data = build();
        data.tables[0].boss.chain_blocks = { version: 1 };
        return data;
    };
    blocks.edit('只编辑 Boss 自由链');
    blocks.requests.length = 0;
    await blocks.jobSave();
    ok(blocks.jobIsDirty() && !blocks.requests.some(r => r[0] === '/save_job') &&
        blocks.els.jobStatus.textContent.includes('重启'), '旧服务禁止将自由链静默编译为三链，保留草稿');
    blocks.intercept = url => url === '/list_jobs' && response({ jobs: [job('A')], chain_blocks_version: 1 });
    await blocks.jobSave();
    ok(!blocks.jobIsDirty() && blocks.requests.some(r => r[0] === '/set_current_job' && r[1].code === 'A'),
        '更新服务后可重试，保存成功设为当前作业');
    await testOuterPickCapacity();
    done('未保存改动与作业集读写');
}
run().catch(e => { console.error(e); process.exitCode = 1; });

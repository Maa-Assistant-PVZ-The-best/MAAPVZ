// 完整界面包与编辑器之间的数据接口。只传显示所需的副本，写操作复用已有编辑器入口。
const jobUiActions = (() => {
    'use strict';
    const byId = id => document.getElementById(id);
    const panels = [
        ['jobs', '打开作业集', 'jobPickBtn'],
        ['assignment', '配置作业链', 'jobChainBtn'],
        ['overview', '设置总览', 'jobOverviewBtn'],
        ['layout', '布局配置', 'jobLayoutBtn'],
        ['copy', '复制阵容', 'jobCopyTable'],
        ['world', '适配世界', 'worldToggle'],
        ['notes', '备注和标签', 'notesToggle'],
        ['ref', '对照', 'refToggle'],
        ['outer', '局外选卡', 'outerPickBtn'],
        ['pre', '战前动作', 'battlePreBtn'],
        ['artifact', '神器', () => jobOpenArtifactPicker(jobIsBossBoard() ? 'boss' : 'normal')],
        ['supply', '补给选取', 'supplyToggle'],
        ['more', '更多动作', () => jobOpenMoreList()],
        ['chains', '种植顺序', () => jobOpenBlockEditor()],
        ['end', '收尾设置', () => jobOpenBlockEditor('end')],
        ['advanced', '高级设置', 'jobAdvBtn']
    ];
    const settings = [
        ['lineup', '换阵', 'tfLineupMode'],
        ['deck', '编队号', 'tfDeckNo', 'tfLineupMode'],
        ['bossLineup', 'Boss 关换阵', 'tfBossLineupMode'],
        ['bossDeck', 'Boss 关编队号', 'tfBossDeckNo', 'tfBossLineupMode'],
        ['fail', '失败后', 'tfFailAfter']
    ];
    const availablePanels = boss => panels.filter(([id]) => id !== 'supply' || boss);
    const availableSettings = () => settings.filter(([, , , when]) => !when || byId(when).value === 'deck');
    const tools = () => JOB_BOARD_ACTIONS.filter(a => !a.reserved && a.implemented !== false &&
        (a.builtin || a.inMore || (a.artifactSwipe && jobSwipeArtifactOf())));
    const generic = () => [...JOB_GENERIC_ACTIONS, ...JOB_MORE_ACTIONS];

    function snapshot() {
        const t = jobTables[currentTable];
        if (!t) throw new Error('阵容表尚未就绪。');
        const boss = jobIsBossBoard(), board = jobCurrentBoard();
        // 旧表在副本上还原链条和动作。复用这份计划查询落子去向，避免每个槽重新解析。
        const field = boss ? 'bossBlockPlan' : 'blockPlan';
        const plan = t[field] || jobBlockPlan(t, board, boss);
        const targets = jobPlacementTargets({ [field]: plan }, boss);
        const target = slot => jobPlacementTarget(t, jobSlotKeyOfArmed(slot), boss, targets).index;
        const catalog = new Map(jobBlockCatalog(t, board, boss).map(entry => [entry.ref, entry]));
        const chains = plan.blocks.map(b => ({
            name: b.name, type: jobBlockType(b), skipped: jobBlockSkipped(b),
            steps: b.actions.map(a => {
                const entry = catalog.get(a.ref);
                return { name: entry?.label || '动作已删除', missing: !entry };
            })
        }));
        const slots = Array.from({ length: 8 }, (_, i) => {
            const slot = i + 1;
            const state = boss ? jobBossSlotState(t, slot) : 'own';
            return { slot, name: jobSlotNameCtx(t, slot, boss), state: state === 'override' ? 'own' : state, target: target(slot) };
        });
        const cells = board.map(row => row.map(cell => cell.map(item => ({
            name: item.plant?.name || item.label || item.id,
            slot: jobBoardActionById(item.id)?.armedNo || (/^card[1-8]$/.test(item.id) ? Number(item.id.slice(4)) : 0)
        }))));
        const boardTools = tools().map(a => ({
            slot: a.armedNo, name: (a.artifactSwipe && jobSwipeArtifactOf()?.name) || a.name, target: target(a.armedNo)
        }));
        // 切表或切关后，宿主可能保留着上一侧的空槽编号。
        const armed = [...slots, ...boardTools].some(s => s.name && s.slot === jobArmedSlot) ? jobArmedSlot : 0;
        return {
            name: jobMeta.name || '', world: jobGetWorld(), status: byId('jobStatus').textContent,
            table: currentTable, tables: jobTables.map((_, index) => ({ index, name: jobTableName(index) })),
            boss, armed, slots, board: cells, chains, tools: boardTools,
            generic: generic().map(({ id, name }) => ({ id, name })),
            targets: targets.map(({ index, name, type }) => ({ index, name, type })),
            canUndo: undoStack.length > 1, canRedo: redoStack.length > 0,
            panels: availablePanels(boss).map(([id, name]) => ({ id, name })),
            settings: availableSettings().map(([id, name, input]) => {
                const el = byId(input);
                return { id, name, value: el.value, options: Array.from(el.options, o => ({ value: o.value, name: o.text })) };
            })
        };
    }

    function check(value, message = '操作参数无效，请检查字段、类型和范围。') {
        if (!value) throw new Error(message);
    }
    function fields(obj, keys) {
        check(obj && Object.getPrototypeOf(obj) === Object.prototype && Object.keys(obj).length === keys.length &&
            keys.every(k => Object.prototype.hasOwnProperty.call(obj, k)));
    }
    const validIndex = (n, length) => Number.isInteger(n) && n >= 0 && n < length;
    const plantSlot = n => Number.isInteger(n) && n >= 1 && n <= 8;
    function checkSlot(slot) {
        if (plantSlot(slot)) {
            check(jobSlotNameCtx(jobTables[currentTable], slot, jobIsBossBoard()), '请先为这个槽位选择植物。');
        } else check(tools().some(a => a.armedNo === slot), '请先选择植物或落子工具。');
    }
    function checkCell(row, col) {
        const board = jobCurrentBoard();
        check(validIndex(row, board.length) && validIndex(col, board[row].length));
    }
    function openSelection(selection, multi) {
        const { blocks } = jobBlockPlan(jobTables[currentTable], jobCurrentBoard(), jobIsBossBoard());
        check(Array.isArray(selection) && selection.length && selection.length <= blocks.reduce((n, b) => n + b.actions.length, 0));
        const seen = new Set();
        const positions = Array.from(selection, pos => {
            fields(pos, ['chain', 'step']);
            const { chain: i, step: j } = pos;
            check(validIndex(i, blocks.length) && validIndex(j, blocks[i].actions.length));
            const key = i + '/' + j;
            check(!seen.has(key), '选区包含重复的步骤。');
            seen.add(key);
            return { i, j };
        });
        jobOpenBlockEditor({ selection: positions, multi });
    }

    // 命令签名与下载提示词共用一份表。扩展只能传已登记的键或数字下标，不能指定选择器和函数。
    const commands = {
        undo: [[], '撤销', () => undoBoard()],
        redo: [[], '重做', () => redoBoard()],
        table: [['index'], '切换阵容表，使用 tables 中的 index', ({ index }) => {
            check(validIndex(index, jobTables.length));
            if (index !== currentTable) jobCycleTable(index - currentTable);
        }],
        board: [['boss'], '切换棋盘，boss 是布尔值', ({ boss }) => {
            check(typeof boss === 'boolean');
            if (boss !== jobIsBossBoard()) document.querySelector(boss ? '#tabHeaders [data-tab="late"]' : '#tabHeaders [data-tab="early"]').click();
        }],
        pick: [['slot'], '打开原生植物选择器，slot 为 1–8', ({ slot }) => {
            check(plantSlot(slot));
            jobOpenPicker(slot);
        }],
        arm: [['slot'], '选中有植物的槽位或落子工具，传 0 取消选中', ({ slot }) => {
            if (slot !== 0) checkSlot(slot);
            if (jobArmedSlot === slot) return;
            if (plantSlot(slot)) {
                byId('jobSlots').querySelector('[data-slot="' + slot + '"]').click();
                return;
            }
            // 「更多」里的工具在首次落子前没有对应的原生按钮。
            jobArmedSlot = slot;
            jobRenderSlots();
            byId('jobStatus').textContent = slot ? '已选中「' + tools().find(a => a.armedNo === slot).name + '」' : '';
        }],
        target: [['slot', 'index'], '设置该槽位或工具的后续落子去向，使用 targets 中的 index', ({ slot, index }) => {
            checkSlot(slot);
            const t = jobTables[currentTable];
            const target = jobPlacementTargets(t).find(item => item.index === index);
            check(target);
            jobChangePlacementTarget(t, slot, target.id);
        }],
        place: [['row', 'col'], '使用当前选中的槽位或工具落子，允许同格多次放置', ({ row, col }) => {
            checkCell(row, col);
            checkSlot(jobArmedSlot);
            const grid = byId(jobIsBossBoard() ? 'gridLate' : 'gridEarly');
            grid.querySelector('.cell[data-r="' + row + '"][data-c="' + col + '"]').click();
        }],
        queue: [['row', 'col'], '打开非空格的格内顺序面板', ({ row, col }) => {
            checkCell(row, col);
            check(jobOpenCellQueue(row, col), '该格还没有动作。');
        }],
        generic: [['id'], '按 generic 中的 id 打开通用动作插入面板', ({ id }) => {
            const action = generic().find(a => a.id === id);
            check(action);
            if (JOB_GENERIC_ACTIONS.includes(action)) jobOpenGenPicker(action.id);
            else if (action.id === 'custom') jobOpenCustomPicker();
            else jobOpenMorePicker(action.id);
        }],
        step: [['chain', 'step'], '打开指定步骤的参数面板', pos => openSelection([pos], false)],
        multi: [['selection'], '将非空、无重复的 [{chain,step},…] 选区带入原生积木多选，可跨链', ({ selection }) => openSelection(selection, true)],
        setting: [['id', 'value'], '修改 settings 中一项，value 必须为该项 options 中的字符串值', ({ id, value }) => {
            const field = availableSettings().find(([key]) => key === id);
            check(field);
            const el = byId(field[2]);
            const option = Array.from(el.options).find(o => o.value === value && !o.disabled);
            check(option && !el.disabled);
            el.value = option.value;
            el.dispatchEvent(new Event('change', { bubbles: true }));
        }],
        open: [['id'], '按 panels 中的 id 打开内置面板', ({ id }) => {
            const panel = availablePanels(jobIsBossBoard()).find(([key]) => key === id);
            check(panel, '当前棋盘不提供这个面板。');
            const open = panel[2];
            if (typeof open === 'function') open();
            else byId(open).click();
        }]
    };

    function run(action, args = {}) {
        check(typeof action === 'string' && Object.prototype.hasOwnProperty.call(commands, action), '不支持此操作。');
        check(jobTables[currentTable] && !document.body.inert && !jobAnyModalOpen(), '请先完成当前弹窗中的操作。');
        const [keys, , execute] = commands[action];
        fields(args, keys);
        execute(args);
    }

    function description() {
        return [
            '状态是只读快照。所有名称、状态和说明用 textContent 渲染。所有下标都是整数。',
            'name、world、status 为作业集名、主世界和状态文本。table 是当前表下标，tables 为 [{index,name}]。boss 为 true 表示 Boss 关，false 表示普通关。canUndo、canRedo 是布尔值。',
            'slots 为 8 个 {slot,name,state,target}，slot 从 1 起，name 为空时请调用 pick。state 为 own 自选、inherit 沿用或 blocked 已移除。tools 为 [{slot,name,target}]。armed 为当前选中的编号，0 表示未选。',
            'board[row][col] 是该格的 [{name,slot}] 数组，同一格可有多个动作。行 row 和列 col 从 0 起，通常为 5 行 9 列。',
            'chains 为 [{name,type,skipped,steps:[{name,missing}]}]。命令中的 chain、step 是 chains 和 steps 的数组下标，均从 0 起。type 为 once、loop 或 wave。',
            'targets 为 [{index,name,type}]，对应每个槽位和工具的 target。index 是链号（从 1 起，可能不连续），0 表示未编排，不能用数组下标替代。',
            'settings 为 [{id,name,value,options:[{value,name}]}]。generic 和 panels 均为 [{id,name}]，以实时列表为准。可用面板包括 ' +
                panels.map(([id, name]) => id + '（' + name + '）').join('、') + '。supply 仅 Boss 关可用。',
            '命令名称与参数如下。请只在用户操作时发出命令，内置面板打开时先让用户完成操作。不得自动保存、自动落子或尝试操作宿主 DOM。',
            ...Object.entries(commands).map(([key, [args, help]]) => '- ' + key + ' {' + args.join(', ') + '} ' + help)
        ].join('\n');
    }
    return { snapshot, run, description };
})();

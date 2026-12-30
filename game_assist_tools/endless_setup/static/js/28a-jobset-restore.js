// 文件导入、服务端载入与本地草稿共用这些迁移规则。
// 先用 jobPrepareTables 校验临时表，确认载入后再用 jobRestoreOuterPick 恢复局外选卡。

// 与 engine.JobSet.pick_table 一致。必须先读完所有表的 onRestart，才能排除特殊表。
function jobRestoreLevelCovers(tables) {
    const pool = jobLevelTableIndices(tables);
    const starts = tables.map(t => parseInt(t.from_level, 10) || 1);
    const stops = tables.map(t => parseInt(t.to_level, 10));
    if (!pool.some(i => Array.isArray(tables[i].levels))) {
        // 纯旧格式按起始关切换，第一张兜底。只排序索引，不改原表序和换表目标。
        pool.sort((a, b) => starts[a] - starts[b] || a - b);
        pool.forEach((i, n) => { stops[i] = n + 1 < pool.length ? starts[pool[n + 1]] : JOB_MAX_LV + 1; });
        starts[pool[0]] = 1;
    }
    tables.forEach(function (t, i) {
        if (Array.isArray(t.levels)) {
            t.cover = { picks: t.levels.slice() };
            return;
        }
        // 混合图层中没有 levels 的表仍按 [from_level, to_level) 判断。
        const stop = Number.isFinite(stops[i]) ? Math.min(stops[i], JOB_MAX_LV + 1) : JOB_MAX_LV + 1;
        t.cover = { picks: [] };
        for (let lv = Math.max(1, starts[i]); lv < stop; lv++) t.cover.picks.push(lv);
    });
}

// 旧文件可能只携带运行端阵容。与 engine._norm_plants 一样去空、去重并保留顺序。
function jobLegacyPlants(lineup) {
    if (!lineup || !Array.isArray(lineup.plants)) return null;
    return Array.from(new Set(lineup.plants.map(n => typeof n === 'string' ? n.trim() : '').filter(Boolean)));
}

// 文件和本地缓存共用校验、旧版迁移。这里只处理刚解析的临时表，全部成功后再替换编辑器。
// 文件存的是运行时字段，缓存存的是编辑器字段。老缓存里两者可能并存，应保留用户最后的编辑。
function jobPrepareTables(tables, fromCache) {
    if (!Array.isArray(tables) || !tables.length) {
        throw new Error('不是有效的作业集文件（缺 tables）');
    }
    function readField(editor, runtime) {
        if (fromCache && editor !== undefined) return editor;
        return runtime === undefined ? editor : runtime;
    }
    tables.forEach(function (t) {
        if (!t || typeof t !== 'object' || Array.isArray(t)) throw new Error('阵容表格式错误');
        if (t.slots && (typeof t.slots !== 'object' || Array.isArray(t.slots))) throw new Error('卡槽格式错误');
        if (!t.slots) {
            t.slots = {};
            (jobLegacyPlants(t.lineup) || []).forEach((name, i) => { t.slots[i + 1] = name; });
        }
        // ★ 失败后行为（每张表单独，2026-11-02）：旧作业集没有该字段 ->
        //   '' = 跟随 MAA 全局选项（runtime 不注入，行为与旧版一字不差）
        t.failAfter = jobNormFailAfter(readField(t.failAfter, t.fail_after));
        // ★ 重开换表（表级，2026-11-02）：旧作业集没有 -> {count:0,to:0} = 不切换
        t.onRestart = jobNormOnRestart(readField(t.onRestart, t.on_restart));
        delete t.fail_after;
        delete t.on_restart;
        for (let i = 1; i <= 8; i++) if (t.slots[i] === undefined) t.slots[i] = '';
        if (!Array.isArray(t.boardEarly)) t.boardEarly = [];
        if (!Array.isArray(t.boardLate)) t.boardLate = [];
        if (!t.slotModes || typeof t.slotModes !== 'object') t.slotModes = {};
        for (let s = 1; s <= 8; s++) { const k = 'card' + s; if (!t.slotModes[k]) t.slotModes[k] = 'once'; }
        // ★ 落子动作（喂豆/铲子/点击格子/未来扩展）由注册表驱动补默认值
        if (typeof JOB_BOARD_ACTIONS !== 'undefined') {
            JOB_BOARD_ACTIONS.forEach(function (act) {
                if (act && act.id && !t.slotModes[act.id]) t.slotModes[act.id] = 'once';
            });
        } else {
            if (!t.slotModes['feed']) t.slotModes['feed'] = 'once';
            if (!t.slotModes['shovel']) t.slotModes['shovel'] = 'once';
        }
        if (!t.waitAfter || typeof t.waitAfter !== 'object') t.waitAfter = {};
        // ---- boss 关独立配置 ----
        // ★ 旧作业集没有 boss* 字段 -> **保持 null**，boss 关只会等结算、不做种植。
        //   不自动从普通关拷贝（用户明确要求）。
        // ★ 2026-12-06：boss 关也能有收尾链 —— 恢复 bossEndOrder。
        // ★ 2026-12-07：触发改成与普通关统一「循环链跑满 N 圈」（endLoopCount）；
        //   「本关重开满 N 次」的触发已删除，读回时**丢掉** `bossEndAfterRestarts`。
        if (!t.bossSlotModes || typeof t.bossSlotModes !== 'object') t.bossSlotModes = {};
        if (!Array.isArray(t.bossSlotOrder)) t.bossSlotOrder = null;
        if (!Array.isArray(t.bossLoopOrder)) t.bossLoopOrder = null;
        if (!Array.isArray(t.bossEndOrder)) t.bossEndOrder = null;
        if ('bossEndAfterRestarts' in t) delete t.bossEndAfterRestarts;
        // ★ boss 收尾参数（2026-12-06）：null = 沿用普通关；非法值也归 null。
        if (t.bossEndAfterAction !== 'restart' && t.bossEndAfterAction !== 'settle'
            && t.bossEndAfterAction !== 'sub') t.bossEndAfterAction = null;
        if (t.bossEndSubAction !== 'once' && t.bossEndSubAction !== 'end'
            && t.bossEndSubAction !== 'loop') t.bossEndSubAction = null;
        if (!(typeof t.bossEndSettleMs === 'number' && t.bossEndSettleMs >= 0)) {
            t.bossEndSettleMs = null;
        }
        if (!t.bossWaitAfter || typeof t.bossWaitAfter !== 'object') t.bossWaitAfter = {};
        // ★ 2026-12-06：战前动作（§10.28，只作用于普通关）—— 只认 true/false，其余归 null
        const normal = t.non_boss || {};
        t.autoWave = readField(t.autoWave, normal.auto_wave);
        t.zombieSpeed = readField(t.zombieSpeed, normal.zombie_speed);
        ['autoWave', 'zombieSpeed'].forEach(function (k) {
            if (t[k] !== true && t[k] !== false) t[k] = null;
        });
        // 战前等待（毫秒）：非数字/负数归 0
        t.battleWaitMs = readField(t.battleWaitMs, t.battle_wait_ms);
        delete t.battle_wait_ms;
        if (!(typeof t.battleWaitMs === 'number' && t.battleWaitMs >= 0)) t.battleWaitMs = 0;
        // 收尾参数（仅普通关；endLastPostDelay 已删除，等待结算改用节点 timeout）
        if (t.endType !== 'loops') t.endType = 'detect';
        if (typeof t.endPostDelay !== 'number') t.endPostDelay = 15000;
        if (!(typeof t.endLoopCount === 'number' && t.endLoopCount >= 0)) t.endLoopCount = 3;
        if (t.endAfterAction !== 'restart' && t.endAfterAction !== 'settle') t.endAfterAction = 'sub';
        if (typeof t.endSettleMs !== 'number') t.endSettleMs = JOB_END_SETTLE_MS_DEFAULT;
        if (t.endSubAction !== 'once' && t.endSubAction !== 'end') t.endSubAction = 'loop';
        // 补给选取：数组（null/缺失都留空，由 jobSupplyList 填默认）
        if (!Array.isArray(t.supplyPicks)) t.supplyPicks = null;

        // ★ 预留接口字段（16-jobset-reserved.js，见 HANDOFF §10.10）：
        //   pre_battle / pick_favorite / pick_tiers —— 旧作业集没有这些字段，
        //   走默认值（空列表 / false / 空表），行为与旧版**完全一致**。
        if (fromCache) {
            if (typeof jobReservedDefaults === 'function') jobReservedDefaults(t);
        } else if (typeof jobReservedImport === 'function') jobReservedImport(t, t);

        // ★ 编队切换：squad（1..6）是运行时读的权威字段。
        //   读回来时同步成编辑器的 lineupMode / deckNo，
        //   这样「换阵」下拉框和编队号输入框能正确显示。
        //   · squad 是合法 1..6 -> lineupMode='deck', deckNo=它
        //   · 否则                -> 'plants'，编队号给个默认 1（但不生效）
        const _sq = Number(fromCache && t.lineupMode !== undefined
            ? (t.lineupMode === 'deck' ? t.deckNo : null)
            : (t.squadEnabled === false ? null : t.squad));
        if (Number.isInteger(_sq) && _sq >= 1 && _sq <= 6) {
            t.lineupMode = 'deck';
            t.deckNo = _sq;
        } else {
            t.lineupMode = 'plants';
            if (!t.deckNo) t.deckNo = 1;
        }
        delete t.squad;   // 编辑器内部只留 lineupMode/deckNo，导出时再由 jobBuild 生成
        delete t.squadEnabled;

        // ---- boss 关阵容（boss_lineup 是运行时有效值；编辑器状态字段优先）----
        //   bossLineupMode: '' = 沿用普通关 | 'plants' | 'deck'
        //   bossSlots: boss 关槽位覆盖层，三态 —— key 不存在=沿用 / null=已删除 / 字符串=覆盖
        //   旧作业集没有这些字段 -> '' + {} = boss 完全沿用普通关（行为与旧版一致）
        const _bsq = Number(t.boss_squad);
        const _bsqValid = Number.isInteger(_bsq) && _bsq >= 1 && _bsq <= 6;
        const bossPlants = jobLegacyPlants(t.boss_lineup);
        // 空字符串明确表示沿用，不能把导出的有效编队号误当成独立设置。
        if (!['', 'plants', 'deck'].includes(t.bossLineupMode)) {
            t.bossLineupMode = _bsqValid ? 'deck' : (bossPlants && bossPlants.length ? 'plants' : '');
        }
        if (t.bossLineupMode === 'deck' && _bsqValid && (!fromCache || t.bossDeckNo === undefined)) {
            t.bossDeckNo = _bsq;
        } else if (!t.bossDeckNo || !Number.isFinite(Number(t.bossDeckNo))) {
            t.bossDeckNo = 1;
        }
        delete t.boss_squad;
        const hasBossSlots = t.bossSlots && typeof t.bossSlots === 'object' && !Array.isArray(t.bossSlots);
        if (!hasBossSlots) t.bossSlots = {};
        // 旧文件可能仅有完整选卡，覆盖层只是空壳。缓存中用户刚清空的覆盖和显式删除的槽位优先。
        if (t.bossLineupMode === 'plants' && bossPlants && (!fromCache || !hasBossSlots)
                && Object.values(t.bossSlots).every(v => v === '' || v === undefined)) {
            // 导出数组会跳过空槽。与沿用阵容相同就保持原槽号，等统一压实再搬。
            const inherited = jobSlotPlants(t.slots);
            if (inherited.length !== bossPlants.length || inherited.some((name, i) => name !== bossPlants[i])) {
                for (let i = 1; i <= 8; i++) {
                    const name = bossPlants[i - 1] || '';
                    // Boss 比普通关少的槽必须标为删除，否则再导出时会补回普通关的植物。
                    if (name !== t.slots[i]) t.bossSlots[i] = name || null;
                }
            }
        }
        if (t.artifact === undefined) t.artifact = (t.lineup && t.lineup.artifact) || null;
        if (t.bossArtifact === undefined) t.bossArtifact = (t.boss_lineup && t.boss_lineup.artifact) || null;
        // 文件中是下划线字段，缓存优先保留最新编辑（含显式清空）。
        t.artifactBody = readField(t.artifactBody, t.artifact_body) || null;
        t.bossArtifactBody = readField(t.bossArtifactBody, t.boss_artifact_body) || null;
        delete t.artifact_body;
        delete t.boss_artifact_body;
        // 可再生的导出和编译结果不进入自动缓存或每一步撤销快照。
        delete t.boss_lineup;
        delete t.lineup;
        delete t.compiled;
        // （innerWaits 已移除：从未有过消费者，纯遗留字段）
        // 三条链的顺序（缺了会让链条顺序错乱 / 收尾链看起来是空的）
        if (!Array.isArray(t.slotOrder)) t.slotOrder = null;
        if (!Array.isArray(t.loopOrder)) t.loopOrder = null;
        if (!Array.isArray(t.endOrder)) t.endOrder = null;
        // 导入时服务直接编译原文件，末波入口必须与编辑器一致。
        // 本地草稿只保存步骤引用，导出时才重建 chain_blocks。
        if (typeof jobNormalizeBlockPlan === 'function') {
            for (const field of ['blockPlan', 'bossBlockPlan']) {
                const boss = field === 'bossBlockPlan';
                const source = t[field];
                const runtime = (boss ? t.boss : t.non_boss)?.chain_blocks;
                if (source != null) t[field] = jobNormalizeBlockPlan(source, boss);
                if (fromCache) continue;
                const plan = t[field];
                const versions = [source?.version, plan?.version, runtime?.version];
                if (!versions.includes(2)) continue;
                if (versions.some(v => v !== 2) || !Array.isArray(runtime.blocks)
                    || plan.blocks.length !== runtime.blocks.length || plan.blocks.some((b, i) => {
                        const run = runtime.blocks[i];
                        return !run || b.id !== run.id || b.enabled !== run.enabled
                            || (b.enter === 'wave') !== (run.enter === 'wave');
                    })) {
                    throw new Error('末波进入条件与执行计划不一致，请从原编辑器重新导出作业集。');
                }
            }
        }
        delete t.non_boss;
        delete t.boss;
        // 棋盘落点补齐 mode/seq（旧数据没有这两个字段）
        ['boardEarly', 'boardLate'].forEach(function (bk) {
            t[bk].forEach(function (rowArr) {
                if (!Array.isArray(rowArr)) throw new Error('棋盘行格式错误');
                rowArr.forEach(function (cellItems) {
                    if (!Array.isArray(cellItems)) throw new Error('棋盘格格式错误');
                    cellItems.forEach(function (it) {
                        if (!it || typeof it !== 'object' || Array.isArray(it)) throw new Error('落子格式错误');
                        if (typeof it.mode !== 'string') it.mode = 'loop';
                    });
                });
            });
        });

        if (typeof t.label !== 'string') t.label = '';
        if (!Number.isInteger(t.colorIdx) || t.colorIdx < 0) t.colorIdx = null;
        if (typeof t.color !== 'string' || !/^#[0-9a-f]{6}$/i.test(t.color)) delete t.color;
        if (typeof t.iconPlant !== 'string') t.iconPlant = '';
        if (!['auto', 'color', 'plant'].includes(t.iconMode)) t.iconMode = t.iconPlant ? 'plant' : 'auto';
        if (fromCache && !Array.isArray(t.levels) && t.cover && Array.isArray(t.cover.picks))
            t.levels = t.cover.picks.slice();
    });
    jobRestoreLevelCovers(tables);
    return tables;
}

// 自动选卡以外的模式不从文件导入植物，但本地缓存应保留用户临时切换前的选择。
function jobRestoreOuterPick(raw, fromCache) {
    const _op = raw && typeof raw === 'object' ? raw : {};
    const mode = typeof _op.mode === 'string' ? _op.mode.trim() : '';
    const preferred = [_op.order, _op.plants].filter(Array.isArray).flat()
        .map(name => typeof name === 'string' ? name.trim() : '').filter(Boolean);
    // 与 JobSet 一致，旧文件未配置时复用。先判断原始名单，再过滤不属于黄框的手选项。
    // 没有关联文件的新建草稿继续沿用编辑器默认值。
    const auto = mode === 'auto' || _op.fill_remaining === true || preferred.length > 0
        || (fromCache && !jobMeta.code);
    jobOuterPick.mode = mode === 'oneclick' || mode === 'confirm' ? mode : (auto ? 'auto' : 'confirm');
    const keep = fromCache || jobOuterPick.mode === 'auto';
    jobOuterPick.order = keep ? jobOuterEffective(preferred) : [];
    const dist = {};
    if (_op.dist && typeof _op.dist === 'object') {
        for (const rarity of ['白', '绿', '蓝', '紫', '橙']) {
            const n = parseInt(_op.dist[rarity], 10);
            if (Number.isFinite(n) && n >= 0) dist[rarity] = n;
        }
    }
    if (Object.keys(dist).length) jobOuterPick.dist = dist;
    else delete jobOuterPick.dist;
    if (typeof jobOuterRefreshBadge === 'function') jobOuterRefreshBadge();
}

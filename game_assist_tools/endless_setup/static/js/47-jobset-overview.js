
// ============================================================
// 47. 表设置总览（按表分组，**可编辑**）
// ------------------------------------------------------------
//   用户需求（2026-11-02）：
//     「点击后显示各个表的 option 设置就行，比如补给、失败后选项、
//       还没有做的开始前动作、每个表的选卡；局外选卡是全局设置，不用管，
//       而且点击设置后可以设置这个表的单独 option」
//
//   ★ 所以这里**不是只读汇总**，而是「按表分组的设置中心」：
//     每张表一块，列出它的 option，并且**直接在这里改**。
//   ★ 作业集级的全局项（局外选卡 / 识别速率 / 滑动时长 / 世界 / 标签）**不放进来** ——
//     用户明确说「局外选卡是全局设置，不用管」。
//   ★ 改完必须两步收尾（顺序不能反）：
//       ① 如果改的是「当前正在编辑的表」-> 调 jobFillForm() 把主表单同步过去
//          （否则下一次 jobSyncForm 会拿旧控件值把改动盖回去）
//       ② 改数据 -> 重绘 -> 最后 jobSaveLocal（§10.7-A）
//
//   ★ 纯逻辑抽成 jobOverviewTables() / jobOverviewApply()（node 可测）；
//     渲染 jobRenderOverview() 才碰 DOM。
//   ★ 新弹窗三处登记：index.html + base.css(#jobOverviewModal) + 27e 的 JOB_MODAL_SELECTORS。
// ============================================================

// ------------------------------------------------------------
// 数据层（纯函数）
// ------------------------------------------------------------

// 每张表当前的全部 option 值（渲染与断言都用它）
function jobOverviewTables() {
    const tables = (typeof jobTables !== 'undefined' && Array.isArray(jobTables)) ? jobTables : [];
    const byLevel = new Set(jobLevelTableIndices(tables));
    return tables.map(function (t, i) {
        const slots = t.slots || {};
        let nPlants = 0;
        for (let s = 1; s <= 8; s++) {
            if (slots[s] && String(slots[s]).trim()) nPlants++;
        }
        // ★ 补给分两类（25-jobset-supply.js 的约定）：
        //   ordered = 参与排序的项（顺序 = 优先拿哪个，带 ①②③）
        //   pinned  = 「查看」这类**开关型**选项（`pinned: true` / id === 'view'），
        //             **没有顺序**，不能给它编号 —— 用户明确提过这点。
        const supList = (t && typeof jobSupplyList === 'function') ? jobSupplyList(t) : ((t && t.supplyPicks) || []);
        const ordered = [];
        const pinned = [];
        supList.forEach(function (it) {
            const isPinned = (typeof jobSupplyIsPinned === 'function')
                ? jobSupplyIsPinned(it)
                : !!(it && (it.pinned === true || it.id === 'view'));
            (isPinned ? pinned : ordered).push(it);
        });
        return {
            idx: i,
            name: '表' + (i + 1),
            byLevel: byLevel.has(i),
            range: (function () {
                if (!byLevel.has(i)) return '仅在重开时换入';
                if (Array.isArray(t.levels)) return '图层（' + t.levels.length + ' 关）';
                const from = (t.from_level === undefined || t.from_level === null) ? '?' : t.from_level;
                const to = (t.to_level === undefined || t.to_level === null) ? '末' : t.to_level;
                return from + '~' + to;
            })(),
            isCurrent: (typeof currentTable === 'number' && i === currentTable),
            lineupMode: (t.lineupMode === 'deck') ? 'deck' : 'plants',
            deckNo: Math.min(6, Math.max(1, parseInt(t.deckNo) || 1)),
            bossLineupMode: (['plants', 'deck'].indexOf(t.bossLineupMode) !== -1) ? t.bossLineupMode : '',
            bossDeckNo: Math.min(6, Math.max(1, parseInt(t.bossDeckNo) || 1)),
            failAfter: (typeof jobNormFailAfter === 'function')
                ? jobNormFailAfter(t.failAfter) : 'stop',
            // ★ 重开换表（表级）：本关重开 count 次 -> 切到 to 表
            onRestart: (typeof jobNormOnRestart === 'function')
                ? jobNormOnRestart(t.onRestart) : { count: 0, to: 0 },
            // ★ 被谁引用（表序号，1 起）；非空 = 这张表是「特殊表」（不按关卡选）
            referencedBy: (typeof jobTablesReferencing === 'function')
                ? jobTablesReferencing(i + 1) : [],
            supplyOrdered: ordered,       // 有顺序
            supplyPinned: pinned,         // 无顺序（查看…）
            plants: nPlants,
            preBattleCount: Array.isArray(t.preBattle) ? t.preBattle.length : 0,
            // ★ 2026-12-06：战前动作（§10.28）—— **只作用于普通关**（boss 关不做）
            battleWaitMs: (typeof t.battleWaitMs === 'number' && t.battleWaitMs > 0)
                ? Math.floor(t.battleWaitMs) : 0,
            autoWave: (t.autoWave === true || t.autoWave === false) ? t.autoWave : null,
            zombieSpeed: (t.zombieSpeed === true || t.zombieSpeed === false) ? t.zombieSpeed : null
        };
    });
}

// 改一张表的一个 option（**唯一写入口**；返回是否真的改了）
//   field: lineupMode | deckNo | bossLineupMode | bossDeckNo | failAfter
function jobOverviewApply(idx, field, value) {
    const tables = (typeof jobTables !== 'undefined' && Array.isArray(jobTables)) ? jobTables : [];
    const t = tables[idx];
    if (!t) return false;
    let changed = false;
    if (field === 'lineupMode') {
        const m = (value === 'deck') ? 'deck' : 'plants';
        if (t.lineupMode !== m) { t.lineupMode = m; changed = true; }
    } else if (field === 'deckNo') {
        const n = Math.min(6, Math.max(1, parseInt(value) || 1));
        if (t.deckNo !== n) { t.deckNo = n; changed = true; }
    } else if (field === 'bossLineupMode') {
        const m = (value === 'plants' || value === 'deck') ? value : '';
        if (t.bossLineupMode !== m) { t.bossLineupMode = m; changed = true; }
    } else if (field === 'bossDeckNo') {
        const n = Math.min(6, Math.max(1, parseInt(value) || 1));
        if (t.bossDeckNo !== n) { t.bossDeckNo = n; changed = true; }
    } else if (field === 'failAfter') {
        const v = (typeof jobNormFailAfter === 'function')
            ? jobNormFailAfter(value) : 'stop';
        if (t.failAfter !== v) { t.failAfter = v; changed = true; }
    } else if (field === 'onRestartMode') {
        // ★ 两选一：不换表（清空两个） / 重开 n 次后换表（次数最低 1）
        const cur = (typeof jobNormOnRestart === 'function')
            ? jobNormOnRestart(t.onRestart) : { count: 0, to: 0 };
        if (String(value) === '1') {
            if (cur.count < 1) {                 // 切过来时次数最低 1
                t.onRestart = { count: 1, to: cur.to };
                changed = true;
            }
        } else if (cur.count !== 0 || cur.to !== 0) {
            t.onRestart = { count: 0, to: 0 };
            changed = true;
        }
    } else if (field === 'onRestartCount' || field === 'onRestartTo') {
        // ★ 重开换表：两个字段合成一个对象（count / to）；to 不能指向自己；count 最低 1
        const cur = (typeof jobNormOnRestart === 'function')
            ? jobNormOnRestart(t.onRestart) : { count: 0, to: 0 };
        const next = { count: cur.count, to: cur.to };
        if (field === 'onRestartCount') {
            const c = parseInt(value, 10);
            next.count = (Number.isFinite(c) && c >= 1) ? Math.min(9999, Math.floor(c)) : 1;
        } else {
            const to = parseInt(value, 10);
            next.to = (Number.isFinite(to) && to >= 1 && to !== (idx + 1)) ? Math.floor(to) : 0;
        }
        if (next.count !== cur.count || next.to !== cur.to) {
            t.onRestart = next;
            changed = true;
        }
    } else if (field === 'autoWave' || field === 'zombieSpeed') {
        // ★ 战前动作开关（§10.28，只作用于普通关）：'' / 其它 -> null；on -> true；off -> false
        const v = (value === 'on') ? true : (value === 'off' ? false : null);
        if (t[field] !== v) { t[field] = v; changed = true; }
    } else if (field === 'battleWaitMs') {
        let v = parseInt(value, 10);
        if (!Number.isFinite(v) || v < 0) v = 0;
        if (v > 600000) v = 600000;
        if (t.battleWaitMs !== v) { t.battleWaitMs = v; changed = true; }
    }
    if (!changed) return false;
    if (field.startsWith('onRestart') && typeof jobRenderTabs === 'function') jobRenderTabs();

    // ① 改的是当前编辑表 -> 把主表单同步过去（否则 jobSyncForm 会用旧控件值盖回）
    if (idx === currentTable && typeof jobFillForm === 'function') {
        try { jobFillForm(); } catch (e) { /* 表单同步失败不该拖累保存 */ }
    }
    return true;
}

// ------------------------------------------------------------
// 补给：**按指定表** 选/取消一个补给项（25 的 jobToggleSupplyItem 只认 currentTable，
// 这里不能直接复用，否则改的永远是「正在编辑的那张表」）
//   ★ 顺序 = 点击顺序（追加到末尾）；要调顺序仍去棋盘下侧的补给区拖拽。
//   ★ 复用 25 的 SUPPLY_CANDIDATES / jobSupplyList，不另造候选表。
// ------------------------------------------------------------
function _ovSupplyKey(it) {
    if (typeof jobSupplyItemKey === 'function') return jobSupplyItemKey(it);
    return (it && it.id) ? String(it.id) : '';
}

function jobOverviewToggleSupply(idx, candId) {
    const tables = (typeof jobTables !== 'undefined' && Array.isArray(jobTables)) ? jobTables : [];
    const t = tables[idx];
    if (!t || typeof jobSupplyList !== 'function'
        || typeof SUPPLY_CANDIDATES === 'undefined') return false;
    const key = String(candId || '');
    const cand = SUPPLY_CANDIDATES.filter(function (c) { return _ovSupplyKey(c) === key; })[0];
    if (!cand) return false;
    const list = jobSupplyList(t);            // 25 的：没配过会先补默认 5 项
    const at = list.findIndex(function (x) { return _ovSupplyKey(x) === key; });
    if (at >= 0) {
        list.splice(at, 1);
    } else {
        list.push(cand.pinned
            ? { id: cand.id, name: cand.name, img: cand.img, pinned: true }
            : { id: cand.id, name: cand.name, img: cand.img });
    }
    // 改的是当前表 -> 主界面的补给堆叠也跟着刷新
    if (idx === currentTable && typeof jobRenderSupply === 'function') {
        try { jobRenderSupply(); } catch (e) { /* 渲染失败不该拖累保存 */ }
    }
    return true;
}

// ------------------------------------------------------------
// 渲染（这里才碰 DOM）
// ------------------------------------------------------------
function jobRenderOverview() {
    const box = document.getElementById('ovBody');
    if (!box) return;
    const rows = jobOverviewTables();
    box.innerHTML = '';

    const mk = function (tag, cls, txt) {
        const el = document.createElement(tag);
        if (cls) el.className = cls;
        if (txt !== undefined) el.textContent = txt;
        return el;
    };
    const mkSel = function (idx, field, opts, cur, titleTxt) {
        const s = document.createElement('select');
        s.className = 'ov-sel';
        s.dataset.tbl = String(idx);
        s.dataset.field = field;
        if (titleTxt) s.title = titleTxt;
        opts.forEach(function (pair) {
            const o = document.createElement('option');
            o.value = pair[0];
            o.textContent = pair[1];
            s.appendChild(o);
        });
        s.value = cur;
        s.addEventListener('change', function () {
            if (jobOverviewApply(idx, field, this.value)) {
                jobRenderOverview();                 // 重绘
                if (typeof jobSaveLocal === 'function') jobSaveLocal();   // 最后记录
            }
        });
        return s;
    };
    const mkRow = function (labelTxt, node) {
        const r = mk('div', 'ov-row');
        r.appendChild(mk('span', 'ov-k', labelTxt));
        const v = mk('span', 'ov-v');
        if (Array.isArray(node)) node.forEach(function (n) { v.appendChild(n); });
        else if (node) v.appendChild(node);
        r.appendChild(v);
        return r;
    };
    const mkNumSel = function (idx, field, cur, titleTxt) {
        const opts = [];
        for (let n = 1; n <= 6; n++) opts.push([String(n), String(n)]);
        return mkSel(idx, field, opts, String(cur), titleTxt);
    };

    if (!rows.length) {
        box.appendChild(mk('div', 'ov-hint', '（还没有阵容表）'));
        return;
    }

    const hint = document.getElementById('ovHint');
    if (hint) hint.textContent = '共 ' + rows.length + ' 张表 · 改完自动存缓存，记得点「💾 保存此作业集」写进文件';

    rows.forEach(function (r) {
        const card = mk('div', 'ov-card' + (r.isCurrent ? ' ov-cur' : ''));
        // 卡头：表N（区间） + 当前标记 + 切过去
        const head = mk('div', 'ov-card-head');
        head.appendChild(mk('span', 'ov-card-title', r.name));
        head.appendChild(mk('span', 'ov-card-range', r.range));
        if (r.referencedBy && r.referencedBy.length) {
            // ★ 只表达「会被切换过来」这件事，不叫它「特殊表」（2026-11-02 用户要求）
            const sp = mk('span', 'ov-sp-badge',
                '← 表' + r.referencedBy.join('/表') + ' 会切到这里');
            sp.title = r.byLevel ? '所有表都被引用，开局仍按关卡选择阵容表' : '仅在重开条件满足时换到这张表';
            head.appendChild(sp);
        }
        if (r.isCurrent) head.appendChild(mk('span', 'ov-cur-badge', '正在编辑'));
        const go = mk('button', 'ov-go', '切到这张表');
        go.type = 'button';
        go.title = '切到这张表（棋盘/槽位/补给都会跟着切过去）';
        go.addEventListener('click', function () {
            if (typeof jobLoadTable === 'function') {
                jobLoadTable(r.idx, true);
                if (typeof jobRenderTabs === 'function') jobRenderTabs();
                if (typeof jobFillForm === 'function') jobFillForm();
                if (typeof jobRenderSlots === 'function') jobRenderSlots();
                if (typeof jobRenderSeqChains === 'function') jobRenderSeqChains();
            }
            jobOverviewClose();
        });
        head.appendChild(go);
        card.appendChild(head);

        // ① 选卡 / 编队
        const lineupNodes = [
            mkSel(r.idx, 'lineupMode',
                  [['plants', '选卡'], ['deck', '切换编队']], r.lineupMode,
                  '这张表的换阵方式：选卡 = 走选卡流程；切换到编队 = 直接切编队、跳过选卡')
        ];
        if (r.lineupMode === 'deck') {
            lineupNodes.push(mk('span', 'ov-sub-lbl', '编队号'));
            lineupNodes.push(mkNumSel(r.idx, 'deckNo', r.deckNo, '切换到第几个编队（1-6）'));
        }
        card.appendChild(mkRow('选卡', lineupNodes));

        // ② boss 关阵容
        card.appendChild(mkRow('boss 关',
            mkSel(r.idx, 'bossLineupMode',
                  [['', '沿用普通关'], ['plants', '单独选卡'], ['deck', '切换编队']],
                  r.bossLineupMode,
                  'boss 关自己的阵容方式；「沿用普通关」= boss 关不重新选卡')));
        if (r.bossLineupMode === 'deck') {
            card.appendChild(mkRow('　└ 编队号',
                mkNumSel(r.idx, 'bossDeckNo', r.bossDeckNo, 'boss 关切到第几个编队（1-6）')));
        }

        // ③ 失败后
        card.appendChild(mkRow('失败后',
            mkSel(r.idx, 'failAfter',
                  [['stop', '停止任务'], ['reset', '重置后继续打'], ['continue', '继续挑战']],
                  r.failAfter,
                  '这张表在「无尽坠机」之后怎么做（覆盖 MAA 那边的同名设置）')));

        // ③b ★ 重开换表（2026-11-02）：两选一 ——「不换表」/「重开 n 次后换表」
        //     选了后者才出现次数（最低 1）+ 目标表
        const orNodes = [];
        const orOn = (r.onRestart.count > 0);   // 只看次数：刚切过来时 to 还没选，也要把「次数+目标」露出来
        orNodes.push(mkSel(r.idx, 'onRestartMode',
                           [['0', '不换表'], ['1', '重开 n 次后换表']],
                           orOn ? '1' : '0',
                           '不换表 = 本关重开多少次都用同一张表'));
        if (orOn) {
            orNodes.push(mk('span', 'ov-sub-lbl', '重开满'));
            const cntInput = document.createElement('input');
            cntInput.type = 'number';
            cntInput.min = '1';
            cntInput.max = '9999';
            cntInput.className = 'ov-num';
            cntInput.value = String(r.onRestart.count || 1);
            cntInput.title = '本关重开满几次后换表（最低 1）';
            cntInput.addEventListener('change', function () {
                if (jobOverviewApply(r.idx, 'onRestartCount', this.value)) {
                    jobRenderOverview();
                    if (typeof jobSaveLocal === 'function') jobSaveLocal();
                }
            });
            orNodes.push(cntInput);
            orNodes.push(mk('span', 'ov-sub-lbl', '次 → 切到'));
            // 目标表下拉：不含自己
            const toSel = document.createElement('select');
            toSel.className = 'ov-sel';
            toSel.title = '重开满 N 次后改用这张表（列表里不含自己）';
            const o0 = document.createElement('option');
            o0.value = '0';
            o0.textContent = '（选目标表）';
            toSel.appendChild(o0);
            rows.forEach(function (x) {
                if (x.idx === r.idx) return;
                const o = document.createElement('option');
                o.value = String(x.idx + 1);
                o.textContent = x.name;
                toSel.appendChild(o);
            });
            if (r.onRestart.to > rows.length) {
                const o = document.createElement('option');
                o.value = String(r.onRestart.to);
                o.textContent = '表' + r.onRestart.to + '（已不存在）';
                toSel.appendChild(o);
            }
            toSel.value = String(r.onRestart.to || 0);
            toSel.addEventListener('change', function () {
                if (jobOverviewApply(r.idx, 'onRestartTo', this.value)) {
                    jobRenderOverview();
                    if (typeof jobSaveLocal === 'function') jobSaveLocal();
                }
            });
            orNodes.push(toSel);
        }
        card.appendChild(mkRow('重开换表', orNodes));

        // ③c ★ 战前动作（2026-12-06，设计见 HANDOFF §10.28）
        //     普通关 / boss 关**分开设置**（不要「沿用」）。
        //     数据：battleWaitMs（两关共用，毫秒）+ 四个开关（三态：不设置/开/关）。
        const bpWaitInput = document.createElement('input');
        bpWaitInput.type = 'number';
        bpWaitInput.className = 'ov-num';
        bpWaitInput.min = '0';
        bpWaitInput.max = '600000';
        bpWaitInput.step = '100';
        bpWaitInput.value = String(r.battleWaitMs || 0);
        bpWaitInput.title = '战前等待：进局内后先等多少毫秒再暂停拨开关（0 = 不等；两关共用）';
        bpWaitInput.addEventListener('change', function () {
            if (jobOverviewApply(r.idx, 'battleWaitMs', this.value)) {
                jobRenderOverview();
                if (typeof jobSaveLocal === 'function') jobSaveLocal();
            }
        });
        card.appendChild(mkRow('战前等待', [bpWaitInput, mk('span', 'ov-sub-lbl', '毫秒')]));

        const BP_OPTS = [['', '不设置'], ['on', '开'], ['off', '关']];
        const bpTri = function (v) {
            return (typeof jobTriToSel === 'function') ? jobTriToSel(v, '') : '';
        };
        card.appendChild(mkRow('自动刷新', [
            mkSel(r.idx, 'autoWave', BP_OPTS, bpTri(r.autoWave),
                  '进局内后自动暂停，把「自动刷新下一波」拨到该状态（普通关）')
        ]));
        card.appendChild(mkRow('场外加速', [
            mkSel(r.idx, 'zombieSpeed', BP_OPTS, bpTri(r.zombieSpeed),
                  '进局内后自动暂停，把「场外加速」拨到该状态（普通关）')
        ]));

        // ④ 补给 —— ★ 单独一块，不再挤在「标签|值」一行里：
        //    · 有顺序的项带 ①②③（顺序 = 优先拿哪个）
        //    · 「查看」这类 pinned 项**没有顺序**，单独一行，只显示 选中/未选
        const t = (typeof jobTables !== 'undefined' && jobTables[r.idx]) ? jobTables[r.idx] : null;
        const cands = (typeof SUPPLY_CANDIDATES !== 'undefined') ? SUPPLY_CANDIDATES : [];
        const supAll = [];
        r.supplyOrdered.forEach(function (x) { supAll.push(_ovSupplyKey(x)); });
        r.supplyPinned.forEach(function (x) { supAll.push(_ovSupplyKey(x)); });

        const sup = mk('div', 'ov-supply');
        sup.appendChild(mk('div', 'ov-supply-title',
            '补给顺序（点击顺序 = 优先拿哪个；左右顺序仍去棋盘下侧拖）'));

        // 4.1 已选（有顺序）
        const lineOrd = mk('div', 'ov-chips');
        r.supplyOrdered.forEach(function (it, k) {
            const key = _ovSupplyKey(it);
            const chip = mk('button', 'ov-chip ov-chip-on', (k + 1) + '  ' + (it.name || key));
            chip.type = 'button';
            chip.title = '点一下取消（后面的自动前移）';
            chip.addEventListener('click', function () {
                if (jobOverviewToggleSupply(r.idx, key)) {
                    jobRenderOverview();
                    if (typeof jobSaveLocal === 'function') jobSaveLocal();
                }
            });
            lineOrd.appendChild(chip);
        });
        if (!r.supplyOrdered.length) lineOrd.appendChild(mk('span', 'ov-ro', '（还没选补给）'));
        sup.appendChild(lineOrd);

        // 4.2 可添加（只列普通项，pinned 项归到 4.3）
        const lineAdd = mk('div', 'ov-chips ov-chips-add');
        lineAdd.appendChild(mk('span', 'ov-line-lbl', '可添加'));
        let nAdd = 0;
        cands.forEach(function (c) {
            const key = _ovSupplyKey(c);
            const isPinned = (typeof jobSupplyIsPinned === 'function')
                ? jobSupplyIsPinned(c) : !!(c && c.pinned);
            if (isPinned || supAll.indexOf(key) !== -1) return;
            nAdd++;
            const chip = mk('button', 'ov-chip ov-chip-add', '＋ ' + (c.name || key));
            chip.type = 'button';
            chip.title = '加进补给，排在最后';
            chip.addEventListener('click', function () {
                if (jobOverviewToggleSupply(r.idx, key)) {
                    jobRenderOverview();
                    if (typeof jobSaveLocal === 'function') jobSaveLocal();
                }
            });
            lineAdd.appendChild(chip);
        });
        if (!nAdd) lineAdd.appendChild(mk('span', 'ov-ro', '（都加过了）'));
        sup.appendChild(lineAdd);

        // 4.3 无顺序的开关项（查看…）
        const linePin = mk('div', 'ov-chips ov-chips-pin');
        linePin.appendChild(mk('span', 'ov-line-lbl', '无顺序'));
        let nPin = 0;
        cands.forEach(function (c) {
            const key = _ovSupplyKey(c);
            const isPinned = (typeof jobSupplyIsPinned === 'function')
                ? jobSupplyIsPinned(c) : !!(c && c.pinned);
            if (!isPinned) return;
            nPin++;
            const on = supAll.indexOf(key) !== -1;
            const chip = mk('button', 'ov-chip' + (on ? ' ov-chip-on' : ''), (on ? '✓ ' : '＋ ') + (c.name || key));
            chip.type = 'button';
            chip.title = on ? '点一下取消' : '点一下选中（它不参与顺序）';
            chip.addEventListener('click', function () {
                if (jobOverviewToggleSupply(r.idx, key)) {
                    jobRenderOverview();
                    if (typeof jobSaveLocal === 'function') jobSaveLocal();
                }
            });
            linePin.appendChild(chip);
        });
        if (nPin) sup.appendChild(linePin);
        if (!t) sup.appendChild(mk('span', 'ov-ro', '—'));
        card.appendChild(sup);

        // ⑤ 开局前动作（还没实现 -> 只显示现状，别给假控件）
        card.appendChild(mkRow('开局前动作',
            mk('span', 'ov-ro',
               r.preBattleCount
                   ? (r.preBattleCount + ' 项已配（接口已预留，**当前版本不执行**）')
                   : '未配置（接口已预留，当前版本不执行）')));

        box.appendChild(card);
    });
}

// ------------------------------------------------------------
// 开关
// ------------------------------------------------------------
function jobOverviewOpen() {
    const p = document.getElementById('jobOverviewModal');
    if (!p) return;
    jobRenderOverview();
    p.classList.add('ov-open');
}
function jobOverviewClose() {
    const p = document.getElementById('jobOverviewModal');
    if (p) p.classList.remove('ov-open');
}
function jobOverviewInit() {
    const btn = document.getElementById('jobOverviewBtn');
    if (btn) btn.addEventListener('click', jobOverviewOpen);
    const close = document.getElementById('ovClose');
    if (close) close.addEventListener('click', jobOverviewClose);
    const done = document.getElementById('ovDone');
    if (done) done.addEventListener('click', jobOverviewClose);
    const modal = document.getElementById('jobOverviewModal');
    if (modal) {
        modal.addEventListener('click', function (ev) {
            if (ev.target === modal) jobOverviewClose();
        });
    }
}

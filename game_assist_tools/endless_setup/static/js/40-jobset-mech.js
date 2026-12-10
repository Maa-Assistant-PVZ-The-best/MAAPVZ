
// ============================================================
// 地图机制层 —— 按主世界在棋盘上叠加该世界的无尽地图机制
//
// ★ 2026-12-04：数据外置（用户要求）
// ★ 2026-12-11：文件从 static/mech.json 迁到 **static/data/mech.json**
//   （用户要求：所有手维数据统一放 data/）。旧文件已删除，这里只读新路径。
//   唯一真源 = static/data/mech.json（Flask 直接可读）
//     {
//       "types":  { 类型: { "icon": "角标", "label": "悬停说明" } },
//       "worlds": { 世界: { "verified": true, "boss": false, "mark": false,
//                          "note": "会拼进角标说明",
//                          "cells": [[行, 列, 类型], ...] } }
//     }
//   · 改「哪些格是什么机制」只改这个 JSON，改完刷新页面（静态资源已 no-store）
//   · 新增机制类型：JSON 的 types 加一条 + base.css 加 .cell.mech-bg-<类型>；
//     只加 types 不加 CSS = 有类名没样式（不报错，只是看不出来）
//   · 世界名必须是「选择世界」里的名字（20-jobset-core.js 的 JOB_WORLDS）
//   · 坐标口径：[行(1-5), 列(1-9), 类型]，从 1 起 —— 与棋盘角标 C/R 相反（C=列、R=行）
//   · 同一格多机制 = 写多条（地宫 2,8 / 3,6 / 4,8 同时是坑道和兵马俑 -> 灰棕斜纹）
//
// ★ 渲染闸门（2026-10-24 用户要求）：只有 verified:true 的世界才画；
//   其余条目只是「暂时记录」，不上棋盘。无尽机制与普通关不同，只能实测。
//   boss:false = boss 棋盘不画；mark:false = 只刷底色/描边，不插图标/悬停说明。
//
// ★ 纯显示层：不参与导出、不影响落子、不进作业集数据。
// ★ 加载失败（文件缺失 / JSON 写错）：机制格不画，底部状态栏提示，其余功能不受影响。
// ============================================================

const JOB_MECH_URL = '/static/data/mech.json';

// 运行时数据（jobMechLoad 填；未加载时为空 -> 机制层是空操作，首屏不会报错）
let MECH_TYPES = {};
let WORLD_MECHANICS = {};
let jobMechLoaded = false;

// ------------------------------------------------------------
// 把 JSON 原始对象校验/归一成运行时表（返回 false = 结构不可用）
//   ★ 宽松策略：单条坏数据（坐标越界 / 类型没登记 / 缺字段）只丢那一条并 warn，
//     不让一个手滑把整张棋盘/整个页面搞挂。
// ------------------------------------------------------------
function jobMechApply(raw) {
    if (!raw || typeof raw !== 'object' || Array.isArray(raw)) {
        console.warn('[mech] JSON 顶层不是对象');
        return false;
    }
    // types：缺了也能加载，但所有机制格都会被「类型没登记」挡掉
    const rawTypes = (raw.types && typeof raw.types === 'object') ? raw.types : {};
    // worlds：标准格式取 raw.worlds；兼容「顶层直接写世界表」的简版
    //   （简版允许同时带 types，所以不能只看有没有 types 段）
    const looksLikeWorlds = function (o) {
        return Object.keys(o).some(function (k) {
            if (k.charAt(0) === '_' || k === 'types') return false;
            const v = o[k];
            return !!v && typeof v === 'object' && Array.isArray(v.cells);
        });
    };
    const rawWorlds = (raw.worlds && typeof raw.worlds === 'object') ? raw.worlds
        : (looksLikeWorlds(raw) ? raw : {});
    if (!Object.keys(rawTypes).length) {
        console.warn('[mech] JSON 缺 types 段（机制类型 -> 图标/说明），机制格不会渲染');
    }
    const types = {};
    Object.keys(rawTypes).forEach(function (k) {
        const t = rawTypes[k];
        if (!t || typeof t !== 'object') {
            console.warn('[mech] types.' + k + ' 不是对象，已跳过');
            return;
        }
        types[k] = {
            icon: (typeof t.icon === 'string') ? t.icon : '',
            label: (typeof t.label === 'string' && t.label) ? t.label : k,
        };
    });
    const worlds = {};
    Object.keys(rawWorlds).forEach(function (w) {
        if (!w || w.charAt(0) === '_' || w === 'types') return;   // 说明键 / 简版格式里混着的 types
        const m = rawWorlds[w];
        if (!m || typeof m !== 'object') {
            console.warn('[mech] worlds.' + w + ' 不是对象，已跳过');
            return;
        }
        if (!Array.isArray(m.cells)) {
            console.warn('[mech] worlds.' + w + ' 缺 cells 数组，已跳过');
            return;
        }
        const cells = [];
        m.cells.forEach(function (c) {
            if (!Array.isArray(c) || c.length < 3) {
                console.warn('[mech] ' + w + ' 的格子不是 [行, 列, 类型]：' + JSON.stringify(c));
                return;
            }
            const r = Number(c[0]), col = Number(c[1]), type = String(c[2]);
            if (!(r >= 1 && r <= 5) || !(col >= 1 && col <= 9)) {
                console.warn('[mech] ' + w + ' 坐标越界（行 1-5 / 列 1-9）：' + JSON.stringify(c));
                return;
            }
            if (!types[type]) {
                console.warn('[mech] ' + w + ' 用了没登记的类型「' + type + '」，先加到 types 里');
                return;
            }
            cells.push([r, col, type]);
        });
        worlds[w] = {
            verified: m.verified === true,
            boss: m.boss !== false,        // 只有显式 false 才不画 boss 棋盘
            mark: m.mark !== false,        // 只有显式 false 才不插图标
            note: (typeof m.note === 'string') ? m.note : '',
            cells: cells,
        };
    });
    MECH_TYPES = types;
    WORLD_MECHANICS = worlds;
    jobMechLoaded = true;
    return true;
}

// ------------------------------------------------------------
// 启动时读一次 static/data/mech.json；到达后补一次全量重绘
//   （首屏 renderBoard 跑在数据之前，那时机制层是空操作）
//   ★ 2026-12-11：旧文件 static/mech.json 已删除，这里只读新路径。
//     写坏了（JSON 语法错 / 结构不对）一律原地报错，不猜、不顶替。
// ------------------------------------------------------------
function jobMechLoad() {
    if (typeof fetch !== 'function') return Promise.resolve(false);
    return fetch(JOB_MECH_URL, { cache: 'no-store' })
        .then(function (r) {
            if (!r.ok) throw new Error('HTTP ' + r.status);
            return r.json();
        })
        .then(function (raw) {
            if (!jobMechApply(raw)) throw new Error('JSON 结构不对');
            console.log('[mech] 已加载 ' + JOB_MECH_URL + '：'
                + Object.keys(WORLD_MECHANICS).length + ' 个世界');
            if (typeof renderAllBoards === 'function') renderAllBoards();
            return true;
        })
        .catch(function (err) {
            console.warn('[mech] 加载 ' + JOB_MECH_URL + ' 失败：', err);
            if (typeof setStatus === 'function') {
                setStatus('⚠️ 地图机制数据没读到（' + JOB_MECH_URL + '），棋盘上的机制色块不显示');
            }
            return false;
        });
}

// ---- 渲染（由 renderBoard 在每次重建格子后调用 —— 机制层必须跟着每一次
//      重建补刷，否则别的重绘路径（renderAllBoards 等）重建 innerHTML 时会
//      把机制层抹掉，表现为"时有时无"（2026-10-24 实锤））----
// 参数：gridId = 刚重建的棋盘元素 id；isBoss = 那块棋盘是不是 boss 棋盘。
function jobRenderMech(gridId, isBoss) {
    if (!jobMechLoaded) return;
    const w = (typeof jobGetWorld === 'function') ? jobGetWorld() : '';
    const m = w && WORLD_MECHANICS[w];
    // ★ 渲染闸门：只有校对完成（verified: true）的世界才允许渲染；
    //   其余条目都是草稿 -> 一律不上棋盘（2026-10-24 用户要求）
    if (!m || m.verified !== true || !m.cells || !m.cells.length) return;
    // ★ boss:false = 该机制只在普通关出现（如失落的黄色格），boss 棋盘不画
    if (isBoss && m.boss === false) return;
    const gridEl = document.getElementById(gridId);
    if (!gridEl) return;
    // 不需要清理旧标记：renderBoard 刚刚 innerHTML='' 重建过整个棋盘
    m.cells.forEach(function (cell) {
        const r = cell[0] - 1, c = cell[1] - 1, type = cell[2];
        const tp = MECH_TYPES[type];
        if (!tp) return;
        const cellEl = gridEl.querySelector('.cell[data-r="' + r + '"][data-c="' + c + '"]');
        if (!cellEl) return;
        cellEl.classList.add('mech-bg-' + type);
        // ★ mark:false = 只刷底色，不放图标/文字（黄色格子就只是个黄格）
        if (m.mark === false) return;
        const mk = document.createElement('span');
        mk.className = 'mech-mark';
        mk.textContent = tp.icon;
        mk.setAttribute('data-tooltip', w + ' · ' + tp.label + (m.note ? '（' + m.note + '）' : ''));
        mk.setAttribute('data-tooltip-delay', '300');
        cellEl.insertBefore(mk, cellEl.firstChild);   // 机制层垫在最底
    });
}
